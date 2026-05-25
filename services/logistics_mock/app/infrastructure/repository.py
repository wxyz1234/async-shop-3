import json
from typing import Any, Awaitable, Callable

from async_shop_shared.config import PostgresSettings
from async_shop_shared.infrastructure.db.migrations import apply_migrations
from services.logistics_mock.app.domain.service import (
    LogisticsDirection,
    LogisticsEvent,
    LogisticsEventType,
    Shipment,
)


class PostgresLogisticsStore:
    def __init__(self, settings: PostgresSettings) -> None:
        self._settings = settings

    async def create_shipment(
        self,
        order_id: str,
        direction: LogisticsDirection,
        shipment_id: str,
        scenario: str,
    ) -> Shipment:
        return await self._with_connection(self._create_shipment)(
            order_id,
            direction,
            shipment_id,
            scenario,
        )

    async def get_shipment(self, shipment_id: str) -> Shipment | None:
        return await self._with_connection(self._get_shipment)(shipment_id)

    async def shipment_scenario(self, shipment_id: str) -> str:
        return await self._with_connection(self._shipment_scenario)(shipment_id)

    async def record_event(self, event: LogisticsEvent) -> None:
        await self._with_connection(self._record_event)(event)

    async def events_for(self, shipment_id: str) -> list[LogisticsEvent]:
        return await self._with_connection(self._events_for)(shipment_id)

    async def activity_log(self, order_id: str) -> dict[str, list[str]]:
        return await self._with_connection(self._activity_log)(order_id)

    async def _create_shipment(
        self,
        connection: Any,
        order_id: str,
        direction: LogisticsDirection,
        shipment_id: str,
        scenario: str,
    ) -> Shipment:
        async with connection.transaction():
            await connection.execute(
                """
                INSERT INTO logistics_mock.shipments (
                    shipment_id, order_id, direction, state, scenario, updated_at
                )
                VALUES ($1, $2, $3, $4, $5, now())
                ON CONFLICT (shipment_id) DO NOTHING
                """,
                shipment_id,
                order_id,
                direction.value,
                LogisticsEventType.CREATED.value,
                scenario,
            )
            exists = await connection.fetchrow(
                """
                SELECT 1
                FROM logistics_mock.shipment_events
                WHERE shipment_id = $1 AND event_type = $2
                LIMIT 1
                """,
                shipment_id,
                LogisticsEventType.CREATED.value,
            )
            if exists is None:
                await self._record_event(
                    connection,
                    LogisticsEvent(shipment_id, LogisticsEventType.CREATED, "shipment created"),
                )
        shipment = await self._get_shipment(connection, shipment_id)
        if shipment is None:
            raise KeyError(f"shipment not found after insert: {shipment_id}")
        return shipment

    async def _get_shipment(self, connection: Any, shipment_id: str) -> Shipment | None:
        row = await connection.fetchrow(
            """
            SELECT shipment_id, order_id, direction
            FROM logistics_mock.shipments
            WHERE shipment_id = $1
            """,
            shipment_id,
        )
        if row is None:
            return None
        route_events = await connection.fetch(
            """
            SELECT payload
            FROM logistics_mock.shipment_events
            WHERE shipment_id = $1 AND event_type = $2
            ORDER BY event_id
            """,
            shipment_id,
            LogisticsEventType.ROUTE_UPDATED.value,
        )
        return Shipment(
            shipment_id=row["shipment_id"],
            order_id=row["order_id"],
            direction=LogisticsDirection(row["direction"]),
            route=[_message_from_payload(event["payload"]) for event in route_events],
        )

    async def _shipment_scenario(self, connection: Any, shipment_id: str) -> str:
        row = await connection.fetchrow(
            """
            SELECT scenario
            FROM logistics_mock.shipments
            WHERE shipment_id = $1
            """,
            shipment_id,
        )
        if row is None:
            return "normal"
        return str(row["scenario"])

    async def _record_event(self, connection: Any, event: LogisticsEvent) -> None:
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

    async def _events_for(self, connection: Any, shipment_id: str) -> list[LogisticsEvent]:
        rows = await connection.fetch(
            """
            SELECT shipment_id, event_type, payload
            FROM logistics_mock.shipment_events
            WHERE shipment_id = $1 AND event_type <> $2
            ORDER BY event_id
            """,
            shipment_id,
            LogisticsEventType.CREATED.value,
        )
        return [
            LogisticsEvent(
                shipment_id=row["shipment_id"],
                event_type=LogisticsEventType(row["event_type"]),
                message=_message_from_payload(row["payload"]),
            )
            for row in rows
        ]

    async def _activity_log(self, connection: Any, order_id: str) -> dict[str, list[str]]:
        shipment_rows = await connection.fetch(
            """
            SELECT shipment_id, direction
            FROM logistics_mock.shipments
            WHERE order_id = $1
            ORDER BY created_at
            """,
            order_id,
        )
        shipment_ids = [row["shipment_id"] for row in shipment_rows]
        rollback_rows = []
        if shipment_ids:
            rollback_rows = await connection.fetch(
                """
                SELECT DISTINCT shipment_id
                FROM logistics_mock.shipment_events
                WHERE shipment_id = ANY($1::text[]) AND event_type = $2
                ORDER BY shipment_id
                """,
                shipment_ids,
                LogisticsEventType.ROLLED_BACK.value,
            )
        return {
            "cancelled_inventory_locks": [],
            "created_payment_bills": [],
            "outbound_orders": [],
            "inbound_orders": [],
            "started_shipments": [row["direction"] for row in shipment_rows],
            "rolled_back_shipments": [row["shipment_id"] for row in rollback_rows],
            "refunded_bills": [],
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


def _message_from_payload(payload: Any) -> str:
    if isinstance(payload, str):
        return str(json.loads(payload).get("message", ""))
    if isinstance(payload, dict):
        return str(payload.get("message", ""))
    return ""
