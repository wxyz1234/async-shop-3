from dataclasses import dataclass, field
from enum import Enum
from typing import Protocol

from async_shop_shared.mocks.profile import MockProfile


class LogisticsDirection(str, Enum):
    OUTBOUND = "OUTBOUND"
    ROLLBACK = "ROLLBACK"
    RETURN = "RETURN"


class LogisticsEventType(str, Enum):
    CREATED = "CREATED"
    RECEIVED = "RECEIVED"
    ROUTE_UPDATED = "ROUTE_UPDATED"
    USER_RECEIVED = "USER_RECEIVED"
    WAREHOUSE_RECEIVED = "WAREHOUSE_RECEIVED"
    ROLLED_BACK = "ROLLED_BACK"


class LogisticsError(RuntimeError):
    pass


class ShipmentNotFound(LogisticsError):
    pass


@dataclass
class Shipment:
    shipment_id: str
    order_id: str
    direction: LogisticsDirection
    route: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class LogisticsEvent:
    shipment_id: str
    event_type: LogisticsEventType
    message: str = ""


class LogisticsStore(Protocol):
    async def create_shipment(
        self,
        order_id: str,
        direction: LogisticsDirection,
        shipment_id: str,
        scenario: str,
    ) -> Shipment:
        ...

    async def get_shipment(self, shipment_id: str) -> Shipment | None:
        ...

    async def shipment_scenario(self, shipment_id: str) -> str:
        ...

    async def record_event(self, event: LogisticsEvent) -> None:
        ...

    async def events_for(self, shipment_id: str) -> list[LogisticsEvent]:
        ...

    async def activity_log(self, order_id: str) -> dict[str, list[str]]:
        ...


class LogisticsMockService:
    def __init__(self, store: LogisticsStore, profile: MockProfile | None = None) -> None:
        self.profile = profile or MockProfile()
        self._store = store

    async def create_shipment(
        self,
        order_id: str,
        direction: LogisticsDirection,
        idempotency_key: str | None = None,
        scenario: str = "normal",
    ) -> Shipment:
        await self.profile.apply()
        shipment_id = idempotency_key or f"ship-{order_id}-{direction.value.lower()}"
        return await self._store.create_shipment(order_id, direction, shipment_id, scenario)

    async def get_shipment(self, shipment_id: str) -> Shipment:
        return await self._require_shipment(shipment_id)

    async def receive_goods(self, shipment_id: str) -> LogisticsEvent:
        await self.profile.apply()
        await self._require_shipment(shipment_id)
        return await self._record_event(
            shipment_id,
            LogisticsEventType.RECEIVED,
            "goods received",
        )

    async def update_route(self, shipment_id: str, location: str) -> LogisticsEvent:
        await self.profile.apply()
        await self._require_shipment(shipment_id)
        if not location:
            raise ValueError("location must not be empty")
        return await self._record_event(shipment_id, LogisticsEventType.ROUTE_UPDATED, location)

    async def deliver(self, shipment_id: str) -> LogisticsEvent:
        await self.profile.apply()
        shipment = await self._require_shipment(shipment_id)
        if shipment.direction != LogisticsDirection.OUTBOUND:
            raise LogisticsError("only outbound shipments are delivered to users")
        return await self._record_event(
            shipment_id,
            LogisticsEventType.USER_RECEIVED,
            "user received",
        )

    async def return_to_warehouse(self, shipment_id: str) -> LogisticsEvent:
        await self.profile.apply()
        shipment = await self._require_shipment(shipment_id)
        if shipment.direction == LogisticsDirection.OUTBOUND:
            raise LogisticsError("outbound shipment must not return directly to warehouse")
        return await self._record_event(
            shipment_id,
            LogisticsEventType.WAREHOUSE_RECEIVED,
            "warehouse received",
        )

    async def rollback(self, shipment_id: str) -> LogisticsEvent:
        await self.profile.apply()
        await self._require_shipment(shipment_id)
        events = await self._store.events_for(shipment_id)
        if any(event.event_type == LogisticsEventType.ROLLED_BACK for event in events):
            return LogisticsEvent(
                shipment_id,
                LogisticsEventType.ROLLED_BACK,
                "shipment rolled back",
            )
        return await self._record_event(
            shipment_id,
            LogisticsEventType.ROLLED_BACK,
            "shipment rolled back",
        )

    async def next_event(self, shipment_id: str) -> LogisticsEvent:
        await self.profile.apply()
        shipment = await self._require_shipment(shipment_id)
        scenario = await self._store.shipment_scenario(shipment_id)
        events = await self._store.events_for(shipment_id)
        event_types = [event.event_type for event in events]

        terminal_event = self._terminal_event_for(shipment.direction, scenario)
        if terminal_event in event_types:
            return LogisticsEvent(shipment_id, terminal_event)

        if LogisticsEventType.RECEIVED not in event_types:
            return await self._record_event(
                shipment_id,
                LogisticsEventType.RECEIVED,
                "goods received",
            )

        if shipment.direction == LogisticsDirection.RETURN:
            if LogisticsEventType.ROUTE_UPDATED not in event_types:
                return await self._record_event(
                    shipment_id,
                    LogisticsEventType.ROUTE_UPDATED,
                    "return in transit",
                )
            return await self._record_event(
                shipment_id,
                LogisticsEventType.WAREHOUSE_RECEIVED,
                "warehouse received",
            )

        if scenario == "shipping_cancel":
            return await self._record_event(
                shipment_id,
                LogisticsEventType.ROLLED_BACK,
                "shipment rolled back",
            )

        if LogisticsEventType.ROUTE_UPDATED not in event_types:
            return await self._record_event(
                shipment_id,
                LogisticsEventType.ROUTE_UPDATED,
                "package in transit",
            )
        return await self._record_event(
            shipment_id,
            LogisticsEventType.USER_RECEIVED,
            "user received",
        )

    async def events_for(self, shipment_id: str) -> list[LogisticsEvent]:
        await self._require_shipment(shipment_id)
        return await self._store.events_for(shipment_id)

    async def activity_log(self, order_id: str) -> dict[str, list[str]]:
        return await self._store.activity_log(order_id)

    async def _record_event(
        self,
        shipment_id: str,
        event_type: LogisticsEventType,
        message: str,
    ) -> LogisticsEvent:
        event = LogisticsEvent(shipment_id=shipment_id, event_type=event_type, message=message)
        await self._store.record_event(event)
        return event

    async def _require_shipment(self, shipment_id: str) -> Shipment:
        shipment = await self._store.get_shipment(shipment_id)
        if shipment is None:
            raise ShipmentNotFound(shipment_id)
        return shipment

    def _terminal_event_for(
        self,
        direction: LogisticsDirection,
        scenario: str,
    ) -> LogisticsEventType:
        if direction == LogisticsDirection.RETURN:
            return LogisticsEventType.WAREHOUSE_RECEIVED
        if scenario == "shipping_cancel":
            return LogisticsEventType.ROLLED_BACK
        return LogisticsEventType.USER_RECEIVED
