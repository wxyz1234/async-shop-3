from async_shop_shared.config import AppSettings


def create_app(settings: AppSettings | None = None):
    settings = settings or AppSettings.from_mapping()
    try:
        from fastapi import FastAPI, HTTPException
        from pydantic import BaseModel, Field
    except ImportError as exc:
        raise RuntimeError("FastAPI is required to run the management API") from exc

    from services.management_api.app.application.handlers import ManagementApi
    from services.management_api.app.infrastructure.mock_clients import HttpMockServiceClient
    from services.management_api.app.infrastructure.repository import InMemoryOrderRepository, PostgresOrderRepository
    from services.management_api.app.infrastructure.temporal import FakeTemporalClient, RealTemporalClient

    app = FastAPI(
        title="异步商城管理 API",
        version="0.1.0",
        openapi_url="/openapi.json",
        docs_url="/docs",
        redoc_url="/redoc",
    )
    if settings.app_env == "docker":
        management_api = ManagementApi(
            PostgresOrderRepository(settings.postgres),
            RealTemporalClient(settings.temporal),
            HttpMockServiceClient(settings.services),
        )
    else:
        management_api = ManagementApi(InMemoryOrderRepository(), FakeTemporalClient())

    class ErrorResponse(BaseModel):
        detail: str

    class OrderItemRequest(BaseModel):
        product_id: str = Field(min_length=1)
        quantity: int = Field(gt=0)
        unit_price_cent: int = Field(ge=0)
        currency: str = "CNY"

    class CreateOrderRequest(BaseModel):
        user_id: str = Field(min_length=1)
        merchant_id: str = Field(min_length=1)
        items: list[OrderItemRequest] = Field(min_length=1)

    class OrderCreatedResponse(BaseModel):
        order_id: str
        workflow_id: str
        state: str
        total_amount_cent: int
        currency: str

    class PaymentInfo(BaseModel):
        bill_id: str
        status: str

    class LogisticsInfo(BaseModel):
        shipment_id: str
        status: str

    class ActivityLogInfo(BaseModel):
        cancelled_inventory_locks: list[str] = Field(default_factory=list)
        created_payment_bills: list[str] = Field(default_factory=list)
        outbound_orders: list[str] = Field(default_factory=list)
        inbound_orders: list[str] = Field(default_factory=list)
        started_shipments: list[str] = Field(default_factory=list)
        rolled_back_shipments: list[str] = Field(default_factory=list)
        refunded_bills: list[str] = Field(default_factory=list)

    class OrderDetailResponse(BaseModel):
        order_id: str
        workflow_id: str
        state: str
        state_history: list[str]
        failure_reason: str | None = None
        payment: PaymentInfo | None = None
        logistics: LogisticsInfo | None = None
        items: list[OrderItemRequest]
        total_amount_cent: int
        currency: str
        activity_log: ActivityLogInfo | None = None

    class CancelOrderResponse(BaseModel):
        order_id: str
        state: str

    class CreateReturnResponse(BaseModel):
        order_id: str
        workflow_id: str
        state: str

    class PaymentCallbackRequest(BaseModel):
        order_id: str = Field(min_length=1)
        bill_id: str = Field(min_length=1)
        status: str = Field(pattern="^(PENDING|SUCCEEDED|FAILED)$")

    class PaymentCallbackResponse(BaseModel):
        order_id: str
        accepted: bool

    class InternalStateRequest(BaseModel):
        state: str = Field(min_length=1)

    class InternalLogisticsRequest(BaseModel):
        shipment_id: str = Field(min_length=1)
        status: str = Field(min_length=1)

    @app.get("/health")
    async def health():
        return {"status": "ok", "env": settings.app_env}

    def _api_error(exc: Exception) -> HTTPException:
        if isinstance(exc, KeyError):
            return HTTPException(status_code=404, detail=str(exc))
        if isinstance(exc, ValueError):
            return HTTPException(status_code=400, detail=str(exc))
        raise exc

    @app.post(
        "/api/v1/orders",
        response_model=OrderCreatedResponse,
        responses={400: {"model": ErrorResponse}},
    )
    async def create_order(request: CreateOrderRequest):
        try:
            return await management_api.create_order(request.model_dump())
        except (KeyError, ValueError) as exc:
            raise _api_error(exc) from exc

    @app.get(
        "/api/v1/orders/{order_id}",
        response_model=OrderDetailResponse,
        responses={404: {"model": ErrorResponse}},
    )
    async def get_order(order_id: str):
        try:
            return await management_api.get_order(order_id)
        except (KeyError, ValueError) as exc:
            raise _api_error(exc) from exc

    @app.post(
        "/api/v1/orders/{order_id}/cancel",
        response_model=CancelOrderResponse,
        responses={404: {"model": ErrorResponse}},
    )
    async def cancel_order(order_id: str):
        try:
            return await management_api.cancel_order(order_id)
        except (KeyError, ValueError) as exc:
            raise _api_error(exc) from exc

    @app.post(
        "/api/v1/orders/{order_id}/returns",
        response_model=CreateReturnResponse,
        responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
    )
    async def create_return(order_id: str):
        try:
            return await management_api.create_return(order_id)
        except (KeyError, ValueError) as exc:
            raise _api_error(exc) from exc

    @app.post(
        "/api/v1/payment-callbacks/mock",
        response_model=PaymentCallbackResponse,
        responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
    )
    async def receive_payment_callback(request: PaymentCallbackRequest):
        try:
            return await management_api.receive_payment_callback(request.model_dump())
        except (KeyError, ValueError) as exc:
            raise _api_error(exc) from exc

    @app.get("/internal/orders/{order_id}/workflow-input")
    async def workflow_input(order_id: str):
        try:
            return await management_api.workflow_input(order_id)
        except (KeyError, ValueError) as exc:
            raise _api_error(exc) from exc

    @app.post("/internal/orders/{order_id}/states")
    async def record_workflow_state(order_id: str, request: InternalStateRequest):
        try:
            return await management_api.record_workflow_state(order_id, request.state)
        except (KeyError, ValueError) as exc:
            raise _api_error(exc) from exc

    @app.post("/internal/orders/{order_id}/logistics")
    async def record_logistics(order_id: str, request: InternalLogisticsRequest):
        try:
            return await management_api.record_logistics(order_id, request.model_dump())
        except (KeyError, ValueError) as exc:
            raise _api_error(exc) from exc

    return app


def main() -> None:
    try:
        import uvicorn
    except ImportError as exc:
        raise RuntimeError("uvicorn is required to run the management API") from exc

    uvicorn.run("services.management_api.app.main:create_app", factory=True, host="0.0.0.0", port=8000)
