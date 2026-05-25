from typing import Any, Awaitable, Callable

from async_shop_shared.config import PostgresSettings
from async_shop_shared.infrastructure.db.migrations import apply_migrations
from services.inventory_mock.app.domain.service import (
    InsufficientStock,
    InventoryLock,
    InventoryLockNotFound,
    InventoryLockStatus,
    InvalidInventoryTransition,
    StockSnapshot,
)


class PostgresInventoryStore:
    def __init__(self, settings: PostgresSettings) -> None:
        self._settings = settings

    async def seed_stock(self, sku: str, quantity: int) -> None:
        await self._with_connection(self._seed_stock)(sku, quantity)

    async def stock_of(self, sku: str) -> StockSnapshot:
        return await self._with_connection(self._stock_of)(sku)

    async def lock_stock(
        self,
        order_id: str,
        items: dict[str, int],
        lock_id: str,
    ) -> InventoryLock:
        return await self._with_connection(self._lock_stock)(order_id, items, lock_id)

    async def cancel_lock(self, lock_id: str) -> InventoryLock:
        return await self._with_connection(self._cancel_lock)(lock_id)

    async def outbound(self, lock_id: str) -> InventoryLock:
        return await self._with_connection(self._outbound)(lock_id)

    async def inbound(self, order_id: str, items: dict[str, int]) -> None:
        await self._with_connection(self._inbound)(order_id, items)

    async def activity_log(self, order_id: str) -> dict[str, list[str]]:
        return await self._with_connection(self._activity_log)(order_id)

    async def _seed_stock(self, connection: Any, sku: str, quantity: int) -> None:
        await connection.execute(
            """
            INSERT INTO inventory_mock.stocks (
                product_id, available_quantity, locked_quantity, updated_at
            )
            VALUES ($1, $2, 0, now())
            ON CONFLICT (product_id) DO UPDATE SET
                available_quantity = EXCLUDED.available_quantity,
                locked_quantity = 0,
                updated_at = now()
            """,
            sku,
            quantity,
        )

    async def _stock_of(self, connection: Any, sku: str) -> StockSnapshot:
        row = await connection.fetchrow(
            """
            SELECT available_quantity, locked_quantity
            FROM inventory_mock.stocks
            WHERE product_id = $1
            """,
            sku,
        )
        if row is None:
            return StockSnapshot(sku=sku, on_hand=0, available=0, locked=0)
        available = int(row["available_quantity"])
        locked = int(row["locked_quantity"])
        return StockSnapshot(
            sku=sku,
            on_hand=available + locked,
            available=available,
            locked=locked,
        )

    async def _lock_stock(
        self,
        connection: Any,
        order_id: str,
        items: dict[str, int],
        lock_id: str,
    ) -> InventoryLock:
        existing = await self._lock_by_id(connection, lock_id)
        if existing is not None:
            return existing

        async with connection.transaction():
            for sku, quantity in items.items():
                snapshot = await self._stock_of(connection, sku)
                if snapshot.available < quantity:
                    raise InsufficientStock(f"insufficient stock for {sku}")
            for sku, quantity in items.items():
                await connection.execute(
                    """
                    UPDATE inventory_mock.stocks
                    SET available_quantity = available_quantity - $2,
                        locked_quantity = locked_quantity + $2,
                        updated_at = now()
                    WHERE product_id = $1
                    """,
                    sku,
                    quantity,
                )
                await self._upsert_lock_item(
                    connection,
                    lock_id,
                    order_id,
                    sku,
                    quantity,
                    InventoryLockStatus.LOCKED,
                )
        return InventoryLock(lock_id=lock_id, order_id=order_id, items=dict(items))

    async def _cancel_lock(self, connection: Any, lock_id: str) -> InventoryLock:
        lock = await self._require_lock(connection, lock_id)
        if lock.status == InventoryLockStatus.CANCELLED:
            return lock
        if lock.status == InventoryLockStatus.OUTBOUND:
            raise InvalidInventoryTransition("cannot cancel an outbound lock")

        async with connection.transaction():
            for sku, quantity in lock.items.items():
                await connection.execute(
                    """
                    UPDATE inventory_mock.stocks
                    SET available_quantity = available_quantity + $2,
                        locked_quantity = locked_quantity - $2,
                        updated_at = now()
                    WHERE product_id = $1
                    """,
                    sku,
                    quantity,
                )
            await self._set_lock_state(connection, lock_id, InventoryLockStatus.CANCELLED)
        lock.status = InventoryLockStatus.CANCELLED
        return lock

    async def _outbound(self, connection: Any, lock_id: str) -> InventoryLock:
        lock = await self._require_lock(connection, lock_id)
        if lock.status == InventoryLockStatus.OUTBOUND:
            return lock
        if lock.status != InventoryLockStatus.LOCKED:
            raise InvalidInventoryTransition("only a locked reservation can go outbound")

        async with connection.transaction():
            for sku, quantity in lock.items.items():
                await connection.execute(
                    """
                    UPDATE inventory_mock.stocks
                    SET locked_quantity = locked_quantity - $2,
                        updated_at = now()
                    WHERE product_id = $1
                    """,
                    sku,
                    quantity,
                )
            await self._set_lock_state(connection, lock_id, InventoryLockStatus.OUTBOUND)
        lock.status = InventoryLockStatus.OUTBOUND
        return lock

    async def _inbound(self, connection: Any, order_id: str, items: dict[str, int]) -> None:
        async with connection.transaction():
            for sku, quantity in items.items():
                await connection.execute(
                    """
                    INSERT INTO inventory_mock.stocks (
                        product_id, available_quantity, locked_quantity, updated_at
                    )
                    VALUES ($1, $2, 0, now())
                    ON CONFLICT (product_id) DO UPDATE SET
                        available_quantity =
                            inventory_mock.stocks.available_quantity + EXCLUDED.available_quantity,
                        updated_at = now()
                    """,
                    sku,
                    quantity,
                )
                await connection.execute(
                    """
                    INSERT INTO inventory_mock.inventory_movements (
                        order_id, product_id, quantity, movement_type
                    )
                    VALUES ($1, $2, $3, 'INBOUND')
                    """,
                    order_id,
                    sku,
                    quantity,
                )

    async def _activity_log(self, connection: Any, order_id: str) -> dict[str, list[str]]:
        lock_rows = await connection.fetch(
            """
            SELECT lock_id, state
            FROM inventory_mock.inventory_locks
            WHERE order_id = $1
            GROUP BY lock_id, state
            ORDER BY lock_id
            """,
            order_id,
        )
        movement_rows = await connection.fetch(
            """
            SELECT DISTINCT order_id
            FROM inventory_mock.inventory_movements
            WHERE order_id = $1 AND movement_type = 'INBOUND'
            ORDER BY order_id
            """,
            order_id,
        )
        return {
            "cancelled_inventory_locks": [
                row["lock_id"]
                for row in lock_rows
                if row["state"] == InventoryLockStatus.CANCELLED.value
            ],
            "created_payment_bills": [],
            "outbound_orders": [
                order_id for row in lock_rows if row["state"] == InventoryLockStatus.OUTBOUND.value
            ],
            "inbound_orders": [row["order_id"] for row in movement_rows],
            "started_shipments": [],
            "rolled_back_shipments": [],
            "refunded_bills": [],
        }

    async def _lock_by_id(self, connection: Any, lock_id: str) -> InventoryLock | None:
        rows = await connection.fetch(
            """
            SELECT lock_id, order_id, product_id, quantity, state
            FROM inventory_mock.inventory_locks
            WHERE lock_id = $1
            ORDER BY product_id
            """,
            lock_id,
        )
        if not rows:
            return None
        return InventoryLock(
            lock_id=rows[0]["lock_id"],
            order_id=rows[0]["order_id"],
            items={row["product_id"]: int(row["quantity"]) for row in rows},
            status=InventoryLockStatus(rows[0]["state"]),
        )

    async def _require_lock(self, connection: Any, lock_id: str) -> InventoryLock:
        lock = await self._lock_by_id(connection, lock_id)
        if lock is None:
            raise InventoryLockNotFound(lock_id)
        return lock

    async def _upsert_lock_item(
        self,
        connection: Any,
        lock_id: str,
        order_id: str,
        sku: str,
        quantity: int,
        state: InventoryLockStatus,
    ) -> None:
        await connection.execute(
            """
            INSERT INTO inventory_mock.inventory_locks (
                lock_id, order_id, product_id, quantity, state
            )
            VALUES ($1, $2, $3, $4, $5)
            ON CONFLICT (lock_id, product_id) DO UPDATE SET
                order_id = EXCLUDED.order_id,
                quantity = EXCLUDED.quantity,
                state = EXCLUDED.state
            """,
            lock_id,
            order_id,
            sku,
            quantity,
            state.value,
        )

    async def _set_lock_state(
        self,
        connection: Any,
        lock_id: str,
        state: InventoryLockStatus,
    ) -> None:
        await connection.execute(
            """
            UPDATE inventory_mock.inventory_locks
            SET state = $2
            WHERE lock_id = $1
            """,
            lock_id,
            state.value,
        )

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
