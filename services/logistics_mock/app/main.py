
from typing import Any

from async_shop_shared.config import AppSettings
from async_shop_shared.mocks.app_profile import (
    profile_from_settings,
    profile_to_dict,
    replace_profile,
)
from services.logistics_mock.app.domain.service import (
    LogisticsDirection,
    LogisticsEventType,
    LogisticsMockService,
    LogisticsStore,
)
from services.logistics_mock.app.infrastructure.repository import PostgresLogisticsStore


_profile = profile_from_settings()
_store: LogisticsStore | None = None


class LogisticsMockHttpApi:
    def __init__(self, service: LogisticsMockService) -> None:
        self._service = service

    async def create_shipment(self, payload: dict[str, Any]) -> dict[str, str]:
        order_id = _required_text(payload, "order_id")
        direction = _direction(_required_text(payload, "direction"))
        scenario = str(payload.get("scenario") or "normal")
        shipment_id = f"ship-{order_id}-{direction.value.lower()}"
        shipment = await self._service.create_shipment(
            order_id,
            direction,
            idempotency_key=shipment_id,
            scenario=scenario,
        )
        return {
            "shipment_id": shipment.shipment_id,
            "order_id": shipment.order_id,
            "direction": direction.value,
            "status": LogisticsEventType.CREATED.value,
        }

    async def next_event(self, shipment_id: str) -> dict[str, str]:
        event = await self._service.next_event(shipment_id)
        shipment = await self._service.get_shipment(shipment_id)
        return {
            "shipment_id": shipment_id,
            "order_id": shipment.order_id,
            "direction": shipment.direction.value,
            "status": event.event_type.value,
            "event_type": _workflow_event_type(event.event_type),
        }

    async def rollback(self, shipment_id: str) -> dict[str, str]:
        event = await self._service.rollback(shipment_id)
        shipment = await self._service.get_shipment(shipment_id)
        return {
            "shipment_id": shipment_id,
            "order_id": shipment.order_id,
            "direction": shipment.direction.value,
            "status": event.event_type.value,
            "rolled_back": "true",
        }

    async def activity_log(self, order_id: str) -> dict[str, list[str]]:
        return await self._service.activity_log(order_id)


_api: LogisticsMockHttpApi | None = None


def _service_for_profile() -> LogisticsMockService:
    if _store is None:
        raise RuntimeError("logistics store is not configured")
    return LogisticsMockService(_store, profile=_profile)


def describe_service(settings: AppSettings | None = None) -> dict[str, object]:
    profile = profile_from_settings(settings) if settings is not None else _profile
    return {"service": "logistics-mock", "profile": profile_to_dict(profile)}


def get_profile() -> dict[str, int | float]:
    return profile_to_dict(_profile)


def put_profile(values: dict[str, int | float]) -> dict[str, int | float]:
    global _profile, _api
    _profile = replace_profile(values)
    if _store is not None:
        _api = LogisticsMockHttpApi(_service_for_profile())
    return get_profile()


def create_app():
    global _api, _store
    _store = PostgresLogisticsStore(AppSettings.from_mapping().postgres)
    _api = LogisticsMockHttpApi(_service_for_profile())

    try:
        from fastapi import FastAPI
        from pydantic import BaseModel, Field
    except ImportError as exc:
        raise RuntimeError("FastAPI is required to run logistics-mock") from exc

    class ShipmentRequest(BaseModel):
        order_id: str = Field(min_length=1)
        direction: str = Field(min_length=1)
        scenario: str = "normal"

    app = FastAPI(title="logistics-mock")

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "logistics-mock"}

    @app.post("/shipments")
    async def create_shipment(request: ShipmentRequest) -> dict[str, str]:
        return await _require_api().create_shipment(request.model_dump())

    @app.get("/shipments/{shipment_id}/next-event")
    async def next_event(shipment_id: str) -> dict[str, str]:
        return await _require_api().next_event(shipment_id)

    @app.post("/shipments/{shipment_id}/rollback")
    async def rollback(shipment_id: str) -> dict[str, str]:
        return await _require_api().rollback(shipment_id)

    @app.get("/__test/orders/{order_id}/activity-log")
    async def activity_log(order_id: str) -> dict[str, list[str]]:
        return await _require_api().activity_log(order_id)

    @app.get("/__mock/profile")
    async def read_profile() -> dict[str, int | float]:
        return get_profile()

    @app.put("/__mock/profile")
    async def update_profile(values: dict[str, int | float]) -> dict[str, int | float]:
        return put_profile(values)

    return app


def main() -> None:
    try:
        import uvicorn
    except ImportError as exc:
        raise RuntimeError("uvicorn is required to run logistics-mock") from exc

    uvicorn.run(
        "services.logistics_mock.app.main:create_app",
        factory=True,
        host="0.0.0.0",
        port=8003,
    )


def _required_text(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key} is required")
    return value


def _direction(value: str) -> LogisticsDirection:
    return LogisticsDirection(value)


def _workflow_event_type(event_type: LogisticsEventType) -> str:
    if event_type == LogisticsEventType.WAREHOUSE_RECEIVED:
        return "RETURN_DELIVERED"
    if event_type == LogisticsEventType.ROLLED_BACK:
        return "USER_CANCELLED"
    if event_type == LogisticsEventType.USER_RECEIVED:
        return "DELIVERED"
    return "ROUTE_UPDATED"


def _require_api() -> LogisticsMockHttpApi:
    if _api is None:
        raise RuntimeError("logistics API is not configured")
    return _api
