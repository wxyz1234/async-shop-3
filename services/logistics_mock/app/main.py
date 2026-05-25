
from typing import Any

from async_shop_shared.config import AppSettings
from async_shop_shared.mocks.app_profile import (
    profile_from_settings,
    profile_to_dict,
    replace_profile,
)
from services.logistics_mock.app.domain.service import (
    LogisticsDirection,
    LogisticsMockService,
    LogisticsPersistence,
)
from services.logistics_mock.app.infrastructure.repository import PostgresLogisticsPersistence


_profile = profile_from_settings()
_persistence: LogisticsPersistence | None = None


class LogisticsMockHttpApi:
    def __init__(self, service: LogisticsMockService | None = None) -> None:
        self._service = service or LogisticsMockService(_profile)
        self._shipment_order_ids: dict[str, str] = {}
        self._shipment_directions: dict[str, str] = {}
        self._shipment_scenarios: dict[str, str] = {}
        self._started_shipments: dict[str, list[str]] = {}
        self._rolled_back_shipments: list[str] = []

    async def create_shipment(self, payload: dict[str, Any]) -> dict[str, str]:
        order_id = _required_text(payload, "order_id")
        direction = _direction(_required_text(payload, "direction"))
        scenario = str(payload.get("scenario") or "normal")
        shipment_id = f"ship-{order_id}-{direction.value.lower()}"
        shipment = await self._service.create_shipment(
            order_id,
            direction,
            idempotency_key=shipment_id,
        )
        self._shipment_order_ids[shipment.shipment_id] = order_id
        self._shipment_directions[shipment.shipment_id] = direction.value
        self._shipment_scenarios[shipment.shipment_id] = scenario
        _append_once(self._started_shipments.setdefault(order_id, []), direction.value)
        return {"shipment_id": shipment.shipment_id, "direction": direction.value}

    async def next_event(self, shipment_id: str) -> dict[str, str]:
        direction = self._shipment_directions.get(shipment_id, LogisticsDirection.OUTBOUND.value)
        scenario = self._shipment_scenarios.get(shipment_id, "normal")
        if direction == LogisticsDirection.RETURN.value:
            return {"shipment_id": shipment_id, "event_type": "RETURN_DELIVERED"}
        if scenario == "shipping_cancel":
            return {"shipment_id": shipment_id, "event_type": "USER_CANCELLED"}
        return {"shipment_id": shipment_id, "event_type": "DELIVERED"}

    async def rollback(self, shipment_id: str) -> dict[str, str]:
        await self._service.rollback(shipment_id)
        _append_once(self._rolled_back_shipments, shipment_id)
        return {"shipment_id": shipment_id, "rolled_back": "true"}

    def activity_log(self, order_id: str) -> dict[str, list[str]]:
        return {
            "cancelled_inventory_locks": [],
            "created_payment_bills": [],
            "outbound_orders": [],
            "inbound_orders": [],
            "started_shipments": list(self._started_shipments.get(order_id, [])),
            "rolled_back_shipments": [
                shipment_id
                for shipment_id in self._rolled_back_shipments
                if self._shipment_order_ids.get(shipment_id) == order_id
            ],
            "refunded_bills": [],
        }


_api = LogisticsMockHttpApi()


def _service_for_profile() -> LogisticsMockService:
    return LogisticsMockService(_profile, persistence=_persistence)


def describe_service(settings: AppSettings | None = None) -> dict[str, object]:
    profile = profile_from_settings(settings) if settings is not None else _profile
    return {"service": "logistics-mock", "profile": profile_to_dict(profile)}


def get_profile() -> dict[str, int | float]:
    return profile_to_dict(_profile)


def put_profile(values: dict[str, int | float]) -> dict[str, int | float]:
    global _profile, _api
    _profile = replace_profile(values)
    _api = LogisticsMockHttpApi(_service_for_profile())
    return get_profile()


def create_app():
    global _api, _persistence
    _persistence = PostgresLogisticsPersistence(AppSettings.from_mapping().postgres)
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
        return await _api.create_shipment(request.model_dump())

    @app.get("/shipments/{shipment_id}/next-event")
    async def next_event(shipment_id: str) -> dict[str, str]:
        return await _api.next_event(shipment_id)

    @app.post("/shipments/{shipment_id}/rollback")
    async def rollback(shipment_id: str) -> dict[str, str]:
        return await _api.rollback(shipment_id)

    @app.get("/__test/orders/{order_id}/activity-log")
    async def activity_log(order_id: str) -> dict[str, list[str]]:
        return _api.activity_log(order_id)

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


def _append_once(values: list[str], value: str) -> None:
    if value not in values:
        values.append(value)
