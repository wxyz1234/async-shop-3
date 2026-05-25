
from typing import Any

from async_shop_shared.config import AppSettings
from async_shop_shared.mocks.app_profile import (
    profile_from_settings,
    profile_to_dict,
    replace_profile,
)
from services.inventory_mock.app.domain.service import InventoryMockService, InventoryStore
from services.inventory_mock.app.infrastructure.repository import PostgresInventoryStore


_profile = profile_from_settings()
_store: InventoryStore | None = None


class InventoryMockHttpApi:
    def __init__(self, service: InventoryMockService) -> None:
        self._service = service

    async def lock(self, payload: dict[str, Any]) -> dict[str, Any]:
        order_id = _required_text(payload, "order_id")
        items = _items(payload.get("items"))
        if payload.get("scenario") == "inventory_failure":
            return {"success": False, "reason": "sold out"}

        for sku in items:
            if (await self._service.stock_of(sku)).on_hand == 0:
                await self._service.seed(sku, 1000)
        result = await self._service.lock_stock(
            order_id=order_id,
            items=items,
            idempotency_key=f"lock-{order_id}",
        )
        return {"success": True, "lock_id": result.lock_id}

    async def cancel_lock(self, lock_id: str) -> dict[str, Any]:
        await self._service.cancel_lock(lock_id)
        return {"lock_id": lock_id, "cancelled": True}

    async def outbound(self, lock_id: str) -> dict[str, Any]:
        await self._service.outbound(lock_id)
        return {"lock_id": lock_id, "outbound": True}

    async def inbound(self, payload: dict[str, Any]) -> dict[str, Any]:
        order_id = _required_text(payload, "order_id")
        items = _items(payload.get("items"))
        await self._service.inbound(order_id=order_id, items=items)
        return {"order_id": order_id, "inbound": True}

    async def activity_log(self, order_id: str) -> dict[str, list[str]]:
        return await self._service.activity_log(order_id)


_api: InventoryMockHttpApi | None = None


def _service_for_profile() -> InventoryMockService:
    if _store is None:
        raise RuntimeError("inventory store is not configured")
    return InventoryMockService(_store, profile=_profile)


def describe_service(settings: AppSettings | None = None) -> dict[str, object]:
    profile = profile_from_settings(settings) if settings is not None else _profile
    return {"service": "inventory-mock", "profile": profile_to_dict(profile)}


def get_profile() -> dict[str, int | float]:
    return profile_to_dict(_profile)


def put_profile(values: dict[str, int | float]) -> dict[str, int | float]:
    global _profile, _api
    _profile = replace_profile(values)
    if _store is not None:
        _api = InventoryMockHttpApi(_service_for_profile())
    return get_profile()


def create_app():
    global _api, _store
    _store = PostgresInventoryStore(AppSettings.from_mapping().postgres)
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
        return await _require_api().lock(request.model_dump())

    @app.post("/locks/{lock_id}/cancel")
    async def cancel_lock(lock_id: str) -> dict[str, Any]:
        return await _require_api().cancel_lock(lock_id)

    @app.post("/locks/{lock_id}/outbound")
    async def outbound(lock_id: str) -> dict[str, Any]:
        return await _require_api().outbound(lock_id)

    @app.post("/inbound")
    async def inbound(request: InboundRequest) -> dict[str, Any]:
        return await _require_api().inbound(request.model_dump())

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


def _require_api() -> InventoryMockHttpApi:
    if _api is None:
        raise RuntimeError("inventory API is not configured")
    return _api
