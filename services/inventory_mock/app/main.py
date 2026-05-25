
from typing import Any

from async_shop_shared.config import AppSettings
from async_shop_shared.mocks.app_profile import (
    profile_from_settings,
    profile_to_dict,
    replace_profile,
)
from services.inventory_mock.app.domain.service import InventoryMockService, InventoryPersistence
from services.inventory_mock.app.infrastructure.repository import PostgresInventoryPersistence


_profile = profile_from_settings()
_persistence: InventoryPersistence | None = None


class InventoryMockHttpApi:
    def __init__(self, service: InventoryMockService | None = None) -> None:
        self._service = service or InventoryMockService(_profile)
        self._order_by_lock: dict[str, str] = {}
        self._cancelled_inventory_locks: list[str] = []
        self._outbound_orders: list[str] = []
        self._inbound_orders: list[str] = []

    async def lock(self, payload: dict[str, Any]) -> dict[str, Any]:
        order_id = _required_text(payload, "order_id")
        items = _items(payload.get("items"))
        if payload.get("scenario") == "inventory_failure":
            return {"success": False, "reason": "sold out"}

        for sku in items:
            if self._service.stock_of(sku).on_hand == 0:
                self._service.seed(sku, 1000)
        result = await self._service.lock_stock(
            order_id=order_id,
            items=items,
            idempotency_key=f"lock-{order_id}",
        )
        self._order_by_lock[result.lock_id] = order_id
        return {"success": True, "lock_id": result.lock_id}

    async def cancel_lock(self, lock_id: str) -> dict[str, Any]:
        await self._service.cancel_lock(lock_id)
        _append_once(self._cancelled_inventory_locks, lock_id)
        return {"lock_id": lock_id, "cancelled": True}

    async def outbound(self, lock_id: str) -> dict[str, Any]:
        await self._service.outbound(lock_id)
        order_id = self._order_by_lock.get(lock_id, lock_id.removeprefix("lock-"))
        _append_once(self._outbound_orders, order_id)
        return {"lock_id": lock_id, "outbound": True}

    async def inbound(self, payload: dict[str, Any]) -> dict[str, Any]:
        order_id = _required_text(payload, "order_id")
        items = _items(payload.get("items"))
        await self._service.inbound(order_id=order_id, items=items)
        _append_once(self._inbound_orders, order_id)
        return {"order_id": order_id, "inbound": True}

    def activity_log(self, order_id: str) -> dict[str, list[str]]:
        return {
            "cancelled_inventory_locks": [
                lock_id
                for lock_id in self._cancelled_inventory_locks
                if self._order_by_lock.get(lock_id, lock_id.removeprefix("lock-")) == order_id
            ],
            "created_payment_bills": [],
            "outbound_orders": [value for value in self._outbound_orders if value == order_id],
            "inbound_orders": [value for value in self._inbound_orders if value == order_id],
            "started_shipments": [],
            "rolled_back_shipments": [],
            "refunded_bills": [],
        }


_api = InventoryMockHttpApi()


def _service_for_profile() -> InventoryMockService:
    return InventoryMockService(_profile, persistence=_persistence)


def describe_service(settings: AppSettings | None = None) -> dict[str, object]:
    profile = profile_from_settings(settings) if settings is not None else _profile
    return {"service": "inventory-mock", "profile": profile_to_dict(profile)}


def get_profile() -> dict[str, int | float]:
    return profile_to_dict(_profile)


def put_profile(values: dict[str, int | float]) -> dict[str, int | float]:
    global _profile, _api
    _profile = replace_profile(values)
    _api = InventoryMockHttpApi(_service_for_profile())
    return get_profile()


def create_app():
    global _api, _persistence
    _persistence = PostgresInventoryPersistence(AppSettings.from_mapping().postgres)
    _api = InventoryMockHttpApi(_service_for_profile())

    try:
        from fastapi import FastAPI
        from pydantic import BaseModel, Field
    except ImportError as exc:
        raise RuntimeError("FastAPI is required to run inventory-mock") from exc

    class LockRequest(BaseModel):
        order_id: str = Field(min_length=1)
        items: dict[str, int] = Field(min_length=1)
        scenario: str = "normal"

    class InboundRequest(BaseModel):
        order_id: str = Field(min_length=1)
        items: dict[str, int] = Field(min_length=1)

    app = FastAPI(title="inventory-mock")

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "inventory-mock"}

    @app.post("/locks")
    async def lock(request: LockRequest) -> dict[str, Any]:
        return await _api.lock(request.model_dump())

    @app.post("/locks/{lock_id}/cancel")
    async def cancel_lock(lock_id: str) -> dict[str, Any]:
        return await _api.cancel_lock(lock_id)

    @app.post("/locks/{lock_id}/outbound")
    async def outbound(lock_id: str) -> dict[str, Any]:
        return await _api.outbound(lock_id)

    @app.post("/inbound")
    async def inbound(request: InboundRequest) -> dict[str, Any]:
        return await _api.inbound(request.model_dump())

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
        raise RuntimeError("uvicorn is required to run inventory-mock") from exc

    uvicorn.run(
        "services.inventory_mock.app.main:create_app",
        factory=True,
        host="0.0.0.0",
        port=8001,
    )


def _required_text(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key} is required")
    return value


def _items(raw_items: Any) -> dict[str, int]:
    if not isinstance(raw_items, dict) or not raw_items:
        raise ValueError("items must not be empty")
    return {str(sku): int(quantity) for sku, quantity in raw_items.items()}


def _append_once(values: list[str], value: str) -> None:
    if value not in values:
        values.append(value)
