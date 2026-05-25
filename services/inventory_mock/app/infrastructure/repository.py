from typing import Any, Awaitable, Callable

from async_shop_shared.config import PostgresSettings
from async_shop_shared.infrastructure.db.migrations import apply_migrations
from services.inventory_mock.app.domain.service import InventoryLock, StockSnapshot


class PostgresInventoryPersistence:
    def __init__(self, settings: PostgresSettings) -> None:
        self._settings = settings

    async def record_stock_snapshot(self, snapshot: StockSnapshot) -> None:
        await self._with_connection(self._record_stock_snapshot)(snapshot)

    async def record_inventory_lock(self, lock: InventoryLock) -> None:
        await self._with_connection(self._record_inventory_lock)(lock)

    async def _record_stock_snapshot(self, connection: Any, snapshot: StockSnapshot) -> None:
        await connection.execute(
            """
            INSERT INTO inventory_mock.stocks (
                product_id, available_quantity, locked_quantity, updated_at
            )
            VALUES ($1, $2, $3, now())
            ON CONFLICT (product_id) DO UPDATE SET
                available_quantity = EXCLUDED.available_quantity,
                locked_quantity = EXCLUDED.locked_quantity,
                updated_at = now()
            """,
            snapshot.sku,
            snapshot.available,
            snapshot.locked,
        )

    async def _record_inventory_lock(self, connection: Any, lock: InventoryLock) -> None:
        async with connection.transaction():
            for sku, quantity in lock.items.items():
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
                    lock.lock_id,
                    lock.order_id,
                    sku,
                    quantity,
                    lock.status.value,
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
