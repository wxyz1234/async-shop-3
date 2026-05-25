import json
from typing import Any, Awaitable, Callable

from async_shop_shared.config import PostgresSettings
from async_shop_shared.infrastructure.db.migrations import apply_migrations
from services.logistics_mock.app.domain.service import LogisticsEvent, Shipment


class PostgresLogisticsPersistence:
    def __init__(self, settings: PostgresSettings) -> None:
        self._settings = settings

    async def record_shipment(self, shipment: Shipment) -> None:
        await self._with_connection(self._record_shipment)(shipment)

    async def record_shipment_event(self, event: LogisticsEvent) -> None:
        await self._with_connection(self._record_shipment_event)(event)

    async def _record_shipment(self, connection: Any, shipment: Shipment) -> None:
        await connection.execute(
            """
            INSERT INTO logistics_mock.shipments (
                shipment_id, order_id, direction, state, updated_at
            )
            VALUES ($1, $2, $3, 'CREATED', now())
            ON CONFLICT (shipment_id) DO UPDATE SET
                order_id = EXCLUDED.order_id,
                direction = EXCLUDED.direction,
                updated_at = now()
            """,
            shipment.shipment_id,
            shipment.order_id,
            shipment.direction.value,
        )

    async def _record_shipment_event(self, connection: Any, event: LogisticsEvent) -> None:
        async with connection.transaction():
            await connection.execute(
                """
                INSERT INTO logistics_mock.shipment_events (
                    shipment_id, event_type, payload
                )
                VALUES ($1, $2, $3::jsonb)
                """,
                event.shipment_id,
                event.event_type.value,
                json.dumps({"message": event.message}),
            )
            await connection.execute(
                """
                UPDATE logistics_mock.shipments
                SET state = $2, updated_at = now()
                WHERE shipment_id = $1
                """,
                event.shipment_id,
                event.event_type.value,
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
