from typing import Any, Awaitable, Callable

from async_shop_shared.config import PostgresSettings
from async_shop_shared.infrastructure.db.migrations import apply_migrations
from services.payment_mock.app.domain.service import (
    CallbackPlan,
    PaymentBill,
    PaymentStatus,
    RefundResult,
)


class PostgresPaymentStore:
    def __init__(self, settings: PostgresSettings) -> None:
        self._settings = settings

    async def create_bill(
        self,
        order_id: str,
        amount_cents: int,
        bill_id: str,
        scenario: str,
    ) -> PaymentBill:
        return await self._with_connection(self._create_bill)(
            order_id,
            amount_cents,
            bill_id,
            scenario,
        )

    async def get_bill(self, bill_id: str) -> PaymentBill | None:
        return await self._with_connection(self._get_bill)(bill_id)

    async def get_bill_for_order(self, order_id: str) -> PaymentBill | None:
        return await self._with_connection(self._get_bill_for_order)(order_id)

    async def set_bill_status(self, bill_id: str, status: PaymentStatus) -> PaymentBill:
        return await self._with_connection(self._set_bill_status)(bill_id, status)

    async def bill_scenario(self, bill_id: str) -> str:
        return await self._with_connection(self._bill_scenario)(bill_id)

    async def record_bill_query(self, bill_id: str) -> int:
        return await self._with_connection(self._record_bill_query)(bill_id)

    async def create_refund(self, refund_id: str, bill_id: str) -> RefundResult:
        return await self._with_connection(self._create_refund)(refund_id, bill_id)

    async def record_callback(self, callback: CallbackPlan) -> None:
        await self._with_connection(self._record_callback)(callback)

    async def activity_log(self, order_id: str) -> dict[str, list[str]]:
        return await self._with_connection(self._activity_log)(order_id)

    async def _create_bill(
        self,
        connection: Any,
        order_id: str,
        amount_cents: int,
        bill_id: str,
        scenario: str,
    ) -> PaymentBill:
        await connection.execute(
            """
            INSERT INTO payment_mock.payment_bills (
                bill_id, order_id, amount_cent, currency, state, scenario, updated_at
            )
            VALUES ($1, $2, $3, 'CNY', $4, $5, now())
            ON CONFLICT (bill_id) DO NOTHING
            """,
            bill_id,
            order_id,
            amount_cents,
            PaymentStatus.PENDING.value,
            scenario,
        )
        bill = await self._get_bill(connection, bill_id)
        if bill is None:
            raise KeyError(f"bill not found after insert: {bill_id}")
        return bill

    async def _get_bill(self, connection: Any, bill_id: str) -> PaymentBill | None:
        row = await connection.fetchrow(
            """
            SELECT bill_id, order_id, amount_cent, state
            FROM payment_mock.payment_bills
            WHERE bill_id = $1
            """,
            bill_id,
        )
        return _bill_from_row(row)

    async def _get_bill_for_order(self, connection: Any, order_id: str) -> PaymentBill | None:
        row = await connection.fetchrow(
            """
            SELECT bill_id, order_id, amount_cent, state
            FROM payment_mock.payment_bills
            WHERE order_id = $1
            ORDER BY created_at DESC
            LIMIT 1
            """,
            order_id,
        )
        return _bill_from_row(row)

    async def _set_bill_status(
        self,
        connection: Any,
        bill_id: str,
        status: PaymentStatus,
    ) -> PaymentBill:
        row = await connection.fetchrow(
            """
            UPDATE payment_mock.payment_bills
            SET state = $2, updated_at = now()
            WHERE bill_id = $1
            RETURNING bill_id, order_id, amount_cent, state
            """,
            bill_id,
            status.value,
        )
        if row is None:
            raise KeyError(f"bill not found: {bill_id}")
        return _bill_from_row(row)

    async def _bill_scenario(self, connection: Any, bill_id: str) -> str:
        row = await connection.fetchrow(
            """
            SELECT scenario
            FROM payment_mock.payment_bills
            WHERE bill_id = $1
            """,
            bill_id,
        )
        if row is None:
            return "normal"
        return str(row["scenario"])

    async def _record_bill_query(self, connection: Any, bill_id: str) -> int:
        row = await connection.fetchrow(
            """
            UPDATE payment_mock.payment_bills
            SET query_count = query_count + 1,
                updated_at = now()
            WHERE bill_id = $1
            RETURNING query_count - 1 AS previous_count
            """,
            bill_id,
        )
        if row is None:
            raise KeyError(f"bill not found: {bill_id}")
        return int(row["previous_count"])

    async def _create_refund(
        self,
        connection: Any,
        refund_id: str,
        bill_id: str,
    ) -> RefundResult:
        await connection.execute(
            """
            INSERT INTO payment_mock.payment_refunds (refund_id, bill_id, state)
            VALUES ($1, $2, $3)
            ON CONFLICT (refund_id) DO UPDATE SET
                bill_id = EXCLUDED.bill_id,
                state = EXCLUDED.state
            """,
            refund_id,
            bill_id,
            PaymentStatus.REFUNDED.value,
        )
        return RefundResult(refund_id, bill_id, PaymentStatus.REFUNDED)

    async def _record_callback(self, connection: Any, callback: CallbackPlan) -> None:
        await connection.execute(
            """
            INSERT INTO payment_mock.payment_callbacks (
                callback_id, bill_id, state, delivered
            )
            VALUES ($1, $2, $3, $4)
            ON CONFLICT (callback_id) DO UPDATE SET
                bill_id = EXCLUDED.bill_id,
                state = EXCLUDED.state,
                delivered = EXCLUDED.delivered
            """,
            callback.event_id,
            callback.bill_id,
            callback.status.value,
            not callback.dropped and callback.delivery_count > 0,
        )

    async def _activity_log(self, connection: Any, order_id: str) -> dict[str, list[str]]:
        bill_rows = await connection.fetch(
            """
            SELECT bill_id, order_id
            FROM payment_mock.payment_bills
            WHERE order_id = $1
            ORDER BY created_at
            """,
            order_id,
        )
        bill_ids = [row["bill_id"] for row in bill_rows]
        refund_rows = []
        if bill_ids:
            refund_rows = await connection.fetch(
                """
                SELECT bill_id
                FROM payment_mock.payment_refunds
                WHERE bill_id = ANY($1::text[])
                ORDER BY created_at
                """,
                bill_ids,
            )
        return {
            "cancelled_inventory_locks": [],
            "created_payment_bills": [row["order_id"] for row in bill_rows],
            "outbound_orders": [],
            "inbound_orders": [],
            "started_shipments": [],
            "rolled_back_shipments": [],
            "refunded_bills": [row["bill_id"] for row in refund_rows],
        }

    def _with_connection(
        self,
        callback: Callable[..., Awaitable[Any]],
    ) -> Callable[..., Awaitable[Any]]:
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
                await apply_migrations(connection)
                return await callback(connection, *args, **kwargs)
            finally:
                await connection.close()

        return wrapper


def _bill_from_row(row: Any) -> PaymentBill | None:
    if row is None:
        return None
    return PaymentBill(
        bill_id=row["bill_id"],
        order_id=row["order_id"],
        amount_cents=int(row["amount_cent"]),
        status=PaymentStatus(row["state"]),
    )
