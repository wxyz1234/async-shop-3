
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


class LogisticsPersistence(Protocol):
    async def record_shipment(self, shipment: Shipment) -> None:
        ...

    async def record_shipment_event(self, event: LogisticsEvent) -> None:
        ...


class LogisticsMockService:
    def __init__(
        self,
        profile: MockProfile | None = None,
        persistence: LogisticsPersistence | None = None,
    ) -> None:
        self.profile = profile or MockProfile()
        self._persistence = persistence
        self._shipments: dict[str, Shipment] = {}
        self._events: dict[str, list[LogisticsEvent]] = {}

    async def create_shipment(
        self,
        order_id: str,
        direction: LogisticsDirection,
        idempotency_key: str | None = None,
    ) -> Shipment:
        await self.profile.apply()
        shipment_id = idempotency_key or f"ship-{order_id}-{direction.value.lower()}"
        shipment = self._shipments.get(shipment_id)
        if shipment is None:
            shipment = Shipment(shipment_id=shipment_id, order_id=order_id, direction=direction)
            self._shipments[shipment_id] = shipment
            event = LogisticsEvent(shipment_id, LogisticsEventType.CREATED, "shipment created")
            self._events[shipment_id] = [event]
            await self._record_shipment(shipment)
            await self._record_event(event)
        return shipment

    async def receive_goods(self, shipment_id: str) -> LogisticsEvent:
        await self.profile.apply()
        self._require_shipment(shipment_id)
        return await self._append_and_record_event(
            shipment_id,
            LogisticsEventType.RECEIVED,
            "goods received",
        )

    async def update_route(self, shipment_id: str, location: str) -> LogisticsEvent:
        await self.profile.apply()
        shipment = self._require_shipment(shipment_id)
        if not location:
            raise ValueError("location must not be empty")
        shipment.route.append(location)
        await self._record_shipment(shipment)
        return await self._append_and_record_event(
            shipment_id,
            LogisticsEventType.ROUTE_UPDATED,
            location,
        )

    async def deliver(self, shipment_id: str) -> LogisticsEvent:
        await self.profile.apply()
        shipment = self._require_shipment(shipment_id)
        if shipment.direction != LogisticsDirection.OUTBOUND:
            raise LogisticsError("only outbound shipments are delivered to users")
        return await self._append_and_record_event(
            shipment_id,
            LogisticsEventType.USER_RECEIVED,
            "user received",
        )

    async def return_to_warehouse(self, shipment_id: str) -> LogisticsEvent:
        await self.profile.apply()
        shipment = self._require_shipment(shipment_id)
        if shipment.direction == LogisticsDirection.OUTBOUND:
            raise LogisticsError("outbound shipment must not return directly to warehouse")
        return await self._append_and_record_event(
            shipment_id,
            LogisticsEventType.WAREHOUSE_RECEIVED,
            "warehouse received",
        )

    async def rollback(self, shipment_id: str) -> LogisticsEvent:
        await self.profile.apply()
        self._require_shipment(shipment_id)
        return await self._append_and_record_event(
            shipment_id,
            LogisticsEventType.ROLLED_BACK,
            "shipment rolled back",
        )

    def events_for(self, shipment_id: str) -> list[LogisticsEvent]:
        self._require_shipment(shipment_id)
        return [
            event
            for event in self._events.get(shipment_id, [])
            if event.event_type != LogisticsEventType.CREATED
        ]

    def _append_event(
        self,
        shipment_id: str,
        event_type: LogisticsEventType,
        message: str,
    ) -> LogisticsEvent:
        event = LogisticsEvent(shipment_id=shipment_id, event_type=event_type, message=message)
        self._events.setdefault(shipment_id, []).append(event)
        return event

    async def _append_and_record_event(
        self,
        shipment_id: str,
        event_type: LogisticsEventType,
        message: str,
    ) -> LogisticsEvent:
        event = self._append_event(shipment_id, event_type, message)
        await self._record_event(event)
        return event

    def _require_shipment(self, shipment_id: str) -> Shipment:
        try:
            return self._shipments[shipment_id]
        except KeyError as exc:
            raise ShipmentNotFound(shipment_id) from exc

    async def _record_shipment(self, shipment: Shipment) -> None:
        if self._persistence is None:
            return
        await self._persistence.record_shipment(
            Shipment(
                shipment_id=shipment.shipment_id,
                order_id=shipment.order_id,
                direction=shipment.direction,
                route=list(shipment.route),
            )
        )

    async def _record_event(self, event: LogisticsEvent) -> None:
        if self._persistence is None:
            return
        await self._persistence.record_shipment_event(event)
