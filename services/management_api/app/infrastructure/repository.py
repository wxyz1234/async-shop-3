from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import uuid4

from async_shop_shared.config import PostgresSettings
from async_shop_shared.workflows.models import OrderState, PaymentStatus


@dataclass
class OrderSnapshot:
    order_id: str
    user_id: str
    merchant_id: str
    items: list[dict[str, Any]]
    total_amount_cent: int
    currency: str
    workflow_id: str
    state: OrderState = OrderState.CREATED
    state_history: list[OrderState] = field(default_factory=lambda: [OrderState.CREATED])
    failure_reason: str | None = None
    payment: dict[str, Any] | None = None
    logistics: dict[str, str] | None = None
    activity_log: dict[str, list[str]] = field(default_factory=dict)


class InMemoryOrderRepository:
    def __init__(self) -> None:
        self._orders: dict[str, OrderSnapshot] = {}
        self._next_order_number = 1

    def next_order_id(self) -> str:
        order_id = f"order-{self._next_order_number:06d}"
        self._next_order_number += 1
        return order_id

    async def save_created_order(
        self,
        *,
        order_id: str,
        user_id: str,
        merchant_id: str,
        items: list[dict[str, Any]],
        total_amount_cent: int,
        currency: str,
        workflow_id: str,
    ) -> OrderSnapshot:
        snapshot = OrderSnapshot(
            order_id=order_id,
            user_id=user_id,
            merchant_id=merchant_id,
            items=items,
            total_amount_cent=total_amount_cent,
            currency=currency,
            workflow_id=workflow_id,
        )
        self._orders[order_id] = snapshot
        return snapshot

    async def get_order(self, order_id: str) -> OrderSnapshot:
        try:
            return self._orders[order_id]
        except KeyError as exc:
            raise KeyError(f"order not found: {order_id}") from exc

    async def record_state(self, order_id: str, state: OrderState) -> None:
        snapshot = await self.get_order(order_id)
        snapshot.state = state
        snapshot.state_history.append(state)

    async def record_failure(self, order_id: str, reason: str) -> None:
        snapshot = await self.get_order(order_id)
        snapshot.failure_reason = reason

    async def record_payment(self, order_id: str, *, bill_id: str, status: PaymentStatus) -> None:
        snapshot = await self.get_order(order_id)
        snapshot.payment = {"bill_id": bill_id, "status": status}

    async def record_logistics(self, order_id: str, *, shipment_id: str, status: str) -> None:
        snapshot = await self.get_order(order_id)
        snapshot.logistics = {"shipment_id": shipment_id, "status": status}


class PostgresOrderRepository:
    def __init__(self, settings: PostgresSettings) -> None:
        self._settings = settings

    def next_order_id(self) -> str:
        return f"order-{uuid4().hex[:12]}"

    async def save_created_order(
        self,
        *,
        order_id: str,
        user_id: str,
        merchant_id: str,
        items: list[dict[str, Any]],
        total_amount_cent: int,
        currency: str,
        workflow_id: str,
    ) -> OrderSnapshot:
        await self._with_connection(self._save_created_order)(
            order_id=order_id,
            user_id=user_id,
            merchant_id=merchant_id,
            items=items,
            total_amount_cent=total_amount_cent,
            currency=currency,
            workflow_id=workflow_id,
        )
        return await self.get_order(order_id)

    async def get_order(self, order_id: str) -> OrderSnapshot:
        return await self._with_connection(self._get_order)(order_id)

    async def record_state(self, order_id: str, state: OrderState) -> None:
        snapshot = await self.get_order(order_id)
        await self._with_connection(self._record_state)(
            order_id,
            state,
            snapshot.workflow_id,
            "api",
        )

    async def record_failure(self, order_id: str, reason: str) -> None:
        await self._with_connection(self._record_failure)(order_id, reason)

    async def record_payment(self, order_id: str, *, bill_id: str, status: PaymentStatus) -> None:
        await self._with_connection(self._touch_order)(order_id)

    async def record_logistics(self, order_id: str, *, shipment_id: str, status: str) -> None:
        await self._with_connection(self._record_logistics)(order_id, shipment_id, status)

    async def _save_created_order(
        self,
        connection: Any,
        *,
        order_id: str,
        user_id: str,
        merchant_id: str,
        items: list[dict[str, Any]],
        total_amount_cent: int,
        currency: str,
        workflow_id: str,
    ) -> None:
        async with connection.transaction():
            await connection.execute(
                """
                INSERT INTO orders.orders (
                    order_id, user_id, merchant_id, state, total_amount_cent,
                    total_currency, workflow_id, run_id
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, '')
                ON CONFLICT (order_id) DO UPDATE SET
                    user_id = EXCLUDED.user_id,
                    merchant_id = EXCLUDED.merchant_id,
                    state = EXCLUDED.state,
                    total_amount_cent = EXCLUDED.total_amount_cent,
                    total_currency = EXCLUDED.total_currency,
                    workflow_id = EXCLUDED.workflow_id,
                    updated_at = now()
                """,
                order_id,
                user_id,
                merchant_id,
                OrderState.CREATED.value,
                total_amount_cent,
                currency,
                workflow_id,
            )
            await connection.execute("DELETE FROM orders.order_items WHERE order_id = $1", order_id)
            await connection.executemany(
                """
                INSERT INTO orders.order_items (
                    order_id, product_id, quantity, unit_amount_cent, unit_currency
                )
                VALUES ($1, $2, $3, $4, $5)
                """,
                [
                    (
                        order_id,
                        item["product_id"],
                        item["quantity"],
                        item["unit_price_cent"],
                        item["currency"],
                    )
                    for item in items
                ],
            )

    async def _get_order(self, connection: Any, order_id: str) -> OrderSnapshot:
        row = await connection.fetchrow(
            """
            SELECT order_id, user_id, merchant_id, state, total_amount_cent,
                   total_currency, workflow_id, logistics_shipment_id, logistics_status
            FROM orders.orders
            WHERE order_id = $1
            """,
            order_id,
        )
        if row is None:
            raise KeyError(f"order not found: {order_id}")

        item_rows = await connection.fetch(
            """
            SELECT product_id, quantity, unit_amount_cent, unit_currency
            FROM orders.order_items
            WHERE order_id = $1
            ORDER BY product_id
            """,
            order_id,
        )
        event_rows = await connection.fetch(
            """
            SELECT state
            FROM orders.order_events
            WHERE order_id = $1
            ORDER BY event_id
            """,
            order_id,
        )
        history = _dedupe_consecutive([OrderState(event["state"]) for event in event_rows])
        if not history:
            history = [OrderState(row["state"])]

        return OrderSnapshot(
            order_id=row["order_id"],
            user_id=row["user_id"],
            merchant_id=row["merchant_id"],
            items=[
                {
                    "product_id": item["product_id"],
                    "quantity": item["quantity"],
                    "unit_price_cent": item["unit_amount_cent"],
                    "currency": item["unit_currency"],
                }
                for item in item_rows
            ],
            total_amount_cent=row["total_amount_cent"],
            currency=row["total_currency"],
            workflow_id=row["workflow_id"],
            state=OrderState(row["state"]),
            state_history=history,
            logistics=(
                {
                    "shipment_id": row["logistics_shipment_id"],
                    "status": row["logistics_status"],
                }
                if row["logistics_shipment_id"] is not None
                else None
            ),
        )

    async def _record_state(
        self,
        connection: Any,
        order_id: str,
        state: OrderState,
        workflow_id: str,
        run_id: str,
    ) -> None:
        async with connection.transaction():
            await connection.execute(
                """
                UPDATE orders.orders
                SET state = $2, workflow_id = $3, run_id = $4, updated_at = now()
                WHERE order_id = $1
                """,
                order_id,
                state.value,
                workflow_id,
                run_id,
            )
            await connection.execute(
                """
                INSERT INTO orders.order_events (order_id, state, workflow_id, run_id)
                VALUES ($1, $2, $3, $4)
                ON CONFLICT (order_id, state, workflow_id, run_id) DO NOTHING
                """,
                order_id,
                state.value,
                workflow_id,
                run_id,
            )

    async def _record_failure(self, connection: Any, order_id: str, reason: str) -> None:
        await self._touch_order(connection, order_id)

    async def _record_logistics(
        self,
        connection: Any,
        order_id: str,
        shipment_id: str,
        status: str,
    ) -> None:
        await connection.execute(
            """
            UPDATE orders.orders
            SET logistics_shipment_id = $2,
                logistics_status = $3,
                updated_at = now()
            WHERE order_id = $1
            """,
            order_id,
            shipment_id,
            status,
        )

    async def _touch_order(self, connection: Any, order_id: str) -> None:
        await connection.execute(
            """
            UPDATE orders.orders
            SET updated_at = now()
            WHERE order_id = $1
            """,
            order_id,
        )

    def _with_connection(self, callback: Any) -> Any:
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            import asyncpg

            connection = await asyncpg.connect(
                host=self._settings.host,
                port=self._settings.port,
                database=self._settings.database,
                user=self._settings.user,
                password=self._settings.password,
            )
            try:
                await _apply_migrations(connection)
                return await callback(connection, *args, **kwargs)
            finally:
                await connection.close()

        return wrapper


async def _apply_migrations(connection: Any) -> None:
    migration_path = Path(__file__).resolve().parents[4] / "migrations" / "0001_initial.sql"
    await connection.execute(migration_path.read_text(encoding="utf-8"))


def _dedupe_consecutive(states: list[OrderState]) -> list[OrderState]:
    deduped: list[OrderState] = []
    for state in states:
        if not deduped or deduped[-1] != state:
            deduped.append(state)
    return deduped
