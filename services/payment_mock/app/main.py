
from typing import Any

from async_shop_shared.config import AppSettings
from async_shop_shared.mocks.app_profile import (
    profile_from_settings,
    profile_to_dict,
    replace_profile,
)
from services.payment_mock.app.domain.service import (
    PaymentMockService,
    PaymentStore,
    PaymentStatus,
)
from services.payment_mock.app.infrastructure.repository import PostgresPaymentStore


_profile = profile_from_settings()
_store: PaymentStore | None = None


class PaymentMockHttpApi:
    def __init__(self, service: PaymentMockService) -> None:
        self._service = service

    async def create_bill(self, payload: dict[str, Any]) -> dict[str, str]:
        order_id = _required_text(payload, "order_id")
        amount_cent = int(payload.get("amount_cent", 0))
        scenario = str(payload.get("scenario") or "normal")
        bill = await self._service.create_bill(
            order_id=order_id,
            amount_cents=amount_cent,
            idempotency_key=f"bill-{order_id}",
            scenario=scenario,
        )

        if scenario == "payment_failure" and bill.status == PaymentStatus.PENDING:
            bill = await self._service.mark_failed(bill.bill_id)
        elif scenario != "callback_loss" and bill.status == PaymentStatus.PENDING:
            bill = await self._service.mark_paid(bill.bill_id)
        return {"bill_id": bill.bill_id, "status": bill.status.value}

    async def query_bill(self, bill_id: str) -> dict[str, str]:
        bill = await self._service.query_bill(bill_id)
        return {"bill_id": bill.bill_id, "status": bill.status.value}

    async def bill_for_order(self, order_id: str) -> dict[str, str] | None:
        bill = await self._service.bill_for_order(order_id)
        if bill is None:
            return None
        return {"bill_id": bill.bill_id, "status": bill.status.value}

    async def refund_bill(self, bill_id: str) -> dict[str, str]:
        result = await self._service.refund_bill(bill_id, idempotency_key=f"refund-{bill_id}")
        return {"refund_id": result.refund_id, "bill_id": bill_id, "status": result.status.value}

    async def activity_log(self, order_id: str) -> dict[str, list[str]]:
        return await self._service.activity_log(order_id)


_api: PaymentMockHttpApi | None = None


def _service_for_profile() -> PaymentMockService:
    if _store is None:
        raise RuntimeError("payment store is not configured")
    return PaymentMockService(_store, profile=_profile)


def describe_service(settings: AppSettings | None = None) -> dict[str, object]:
    profile = profile_from_settings(settings) if settings is not None else _profile
    return {
        "service": "payment-mock",
        "profile": profile_to_dict(profile),
    }


def get_profile() -> dict[str, int | float]:
    return profile_to_dict(_profile)


def put_profile(values: dict[str, int | float]) -> dict[str, int | float]:
    global _profile, _api
    _profile = replace_profile(values)
    if _store is not None:
        _api = PaymentMockHttpApi(_service_for_profile())
    return get_profile()


def create_app():
    global _api, _store
    _store = PostgresPaymentStore(AppSettings.from_mapping().postgres)
    _api = PaymentMockHttpApi(_service_for_profile())

    try:
        from fastapi import FastAPI, HTTPException
        from pydantic import BaseModel, Field
    except ImportError as exc:
        raise RuntimeError("FastAPI is required to run payment-mock") from exc

    class BillRequest(BaseModel):
        order_id: str = Field(min_length=1)
        amount_cent: int = Field(gt=0)
        scenario: str = "normal"

    app = FastAPI(title="payment-mock")

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "payment-mock"}

    @app.post("/bills")
    async def create_bill(request: BillRequest) -> dict[str, str]:
        return await _require_api().create_bill(request.model_dump())

    @app.get("/bills/{bill_id}")
    async def query_bill(bill_id: str) -> dict[str, str]:
        return await _require_api().query_bill(bill_id)

    @app.get("/orders/{order_id}/bill")
    async def bill_for_order(order_id: str) -> dict[str, str]:
        bill = await _require_api().bill_for_order(order_id)
        if bill is None:
            raise HTTPException(status_code=404, detail=f"bill not found for order: {order_id}")
        return bill

    @app.post("/bills/{bill_id}/refunds")
    async def refund_bill(bill_id: str) -> dict[str, str]:
        return await _require_api().refund_bill(bill_id)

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
        raise RuntimeError("uvicorn is required to run payment-mock") from exc

    uvicorn.run(
        "services.payment_mock.app.main:create_app",
        factory=True,
        host="0.0.0.0",
        port=8002,
    )


def _required_text(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key} is required")
    return value


def _require_api() -> PaymentMockHttpApi:
    if _api is None:
        raise RuntimeError("payment API is not configured")
    return _api
