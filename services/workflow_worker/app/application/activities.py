from collections import deque
from datetime import timedelta
from typing import Any, Deque, List, Optional, Protocol

from async_shop_shared.config import AppSettings
from services.workflow_worker.app.domain.workflows.compat import activity, workflow
from async_shop_shared.workflows.models import (
    InventoryLockResult,
    LogisticsDirection,
    LogisticsEventType,
    LogisticsOutcome,
    LogisticsShipmentResult,
    OrderState,
    PaymentBillResult,
    PaymentStatus,
)


class ActivityGateway(Protocol):
    async def record_order_state(self, order_id: str, state: OrderState) -> None:
        ...

    async def lock_inventory(self, order_id: str) -> InventoryLockResult:
        ...

    async def cancel_inventory_lock(self, lock_id: str) -> None:
        ...

    async def create_payment_bill(self, order_id: str) -> PaymentBillResult:
        ...

    async def query_payment_bill(self, bill_id: str) -> PaymentStatus:
        ...

    async def stock_outbound(self, order_id: str) -> None:
        ...

    async def stock_inbound(self, order_id: str) -> None:
        ...

    async def start_logistics(
        self, order_id: str, direction: LogisticsDirection
    ) -> LogisticsShipmentResult:
        ...

    async def next_logistics_event(
        self, shipment_id: str, direction: LogisticsDirection
    ) -> LogisticsOutcome:
        ...

    async def rollback_logistics(self, shipment_id: str) -> None:
        ...

    async def refund_payment(self, bill_id: str) -> None:
        ...


class ScriptedActivityGateway:
    def __init__(
        self,
        inventory_lock: Optional[InventoryLockResult] = None,
        payment_bill: Optional[PaymentBillResult] = None,
        payment_queries: Optional[List[PaymentStatus]] = None,
        logistics_events: Optional[List[LogisticsOutcome]] = None,
    ):
        self.inventory_lock = inventory_lock or InventoryLockResult(success=True, lock_id="lock")
        self.payment_bill = payment_bill or PaymentBillResult(bill_id="bill")
        self.payment_queries: Deque[PaymentStatus] = deque(
            payment_queries or [PaymentStatus.SUCCEEDED]
        )
        self.logistics_events: Deque[LogisticsOutcome] = deque(
            logistics_events or [LogisticsOutcome(LogisticsEventType.DELIVERED)]
        )
        self.recorded_states: List[OrderState] = []
        self.cancelled_inventory_locks: List[str] = []
        self.created_payment_bills: List[str] = []
        self.outbound_orders: List[str] = []
        self.inbound_orders: List[str] = []
        self.started_shipments: List[LogisticsDirection] = []
        self.rolled_back_shipments: List[str] = []
        self.refunded_bills: List[str] = []

    async def record_order_state(self, order_id: str, state: OrderState) -> None:
        self.recorded_states.append(state)

    async def lock_inventory(self, order_id: str) -> InventoryLockResult:
        return self.inventory_lock

    async def cancel_inventory_lock(self, lock_id: str) -> None:
        self.cancelled_inventory_locks.append(lock_id)

    async def create_payment_bill(self, order_id: str) -> PaymentBillResult:
        self.created_payment_bills.append(order_id)
        return self.payment_bill

    async def query_payment_bill(self, bill_id: str) -> PaymentStatus:
        if self.payment_queries:
            return self.payment_queries.popleft()
        return PaymentStatus.PENDING

    async def stock_outbound(self, order_id: str) -> None:
        self.outbound_orders.append(order_id)

    async def stock_inbound(self, order_id: str) -> None:
        self.inbound_orders.append(order_id)

    async def start_logistics(
        self, order_id: str, direction: LogisticsDirection
    ) -> LogisticsShipmentResult:
        self.started_shipments.append(direction)
        return LogisticsShipmentResult(
            shipment_id=f"ship-{order_id}-{direction.value.lower()}",
            direction=direction,
        )

    async def next_logistics_event(
        self, shipment_id: str, direction: LogisticsDirection
    ) -> LogisticsOutcome:
        if self.logistics_events:
            return self.logistics_events.popleft()
        if direction == LogisticsDirection.RETURN:
            return LogisticsOutcome(LogisticsEventType.RETURN_DELIVERED)
        return LogisticsOutcome(LogisticsEventType.DELIVERED)

    async def rollback_logistics(self, shipment_id: str) -> None:
        self.rolled_back_shipments.append(shipment_id)

    async def refund_payment(self, bill_id: str) -> None:
        self.refunded_bills.append(bill_id)


class TemporalActivityGateway:
    async def record_order_state(self, order_id: str, state: OrderState) -> None:
        await workflow.execute_activity(
            record_order_state,
            args=[order_id, state.value if isinstance(state, OrderState) else state],
            start_to_close_timeout=timedelta(seconds=10),
        )

    async def lock_inventory(self, order_id: str) -> InventoryLockResult:
        return await workflow.execute_activity(
            lock_inventory,
            order_id,
            start_to_close_timeout=timedelta(seconds=30),
        )

    async def cancel_inventory_lock(self, lock_id: str) -> None:
        await workflow.execute_activity(
            cancel_inventory_lock,
            lock_id,
            start_to_close_timeout=timedelta(seconds=30),
        )

    async def create_payment_bill(self, order_id: str) -> PaymentBillResult:
        return await workflow.execute_activity(
            create_payment_bill,
            order_id,
            start_to_close_timeout=timedelta(seconds=30),
        )

    async def query_payment_bill(self, bill_id: str) -> PaymentStatus:
        raw = await workflow.execute_activity(
            query_payment_bill,
            bill_id,
            start_to_close_timeout=timedelta(seconds=30),
            result_type=str,
        )
        return PaymentStatus(raw)

    async def stock_outbound(self, order_id: str) -> None:
        await workflow.execute_activity(
            stock_outbound,
            order_id,
            start_to_close_timeout=timedelta(seconds=30),
        )

    async def stock_inbound(self, order_id: str) -> None:
        await workflow.execute_activity(
            stock_inbound,
            order_id,
            start_to_close_timeout=timedelta(seconds=30),
        )

    async def start_logistics(
        self, order_id: str, direction: LogisticsDirection
    ) -> LogisticsShipmentResult:
        return await workflow.execute_activity(
            start_logistics,
            args=[order_id, direction.value if isinstance(direction, LogisticsDirection) else direction],
            start_to_close_timeout=timedelta(seconds=30),
        )

    async def next_logistics_event(
        self, shipment_id: str, direction: LogisticsDirection
    ) -> LogisticsOutcome:
        raw = await workflow.execute_activity(
            next_logistics_event,
            args=[shipment_id, direction.value if isinstance(direction, LogisticsDirection) else direction],
            start_to_close_timeout=timedelta(seconds=30),
            result_type=dict,
        )
        et = raw["event_type"] if isinstance(raw, dict) else raw.event_type
        if isinstance(et, list):
            et = "".join(et)
        return LogisticsOutcome(event_type=LogisticsEventType(str(et)))

    async def rollback_logistics(self, shipment_id: str) -> None:
        await workflow.execute_activity(
            rollback_logistics,
            shipment_id,
            start_to_close_timeout=timedelta(seconds=30),
        )

    async def refund_payment(self, bill_id: str) -> None:
        await workflow.execute_activity(
            refund_payment,
            bill_id,
            start_to_close_timeout=timedelta(seconds=30),
        )


@activity.defn
async def record_order_state(order_id: str, state: str) -> None:
    await _http_json(
        "POST",
        f"{_settings().services.api_base_url}/internal/orders/{_url_quote(order_id)}/states",
        {"state": _order_state(state).value},
    )


@activity.defn
async def lock_inventory(order_id: str) -> InventoryLockResult:
    workflow_input = await _workflow_input(order_id)
    response = await _http_json(
        "POST",
        f"{_settings().services.inventory_base_url}/locks",
        {
            "order_id": order_id,
            "items": workflow_input["items"],
            "scenario": workflow_input["scenario"],
        },
    )
    if not response.get("success"):
        return InventoryLockResult(success=False, reason=str(response.get("reason") or "failed"))
    return InventoryLockResult(success=True, lock_id=str(response["lock_id"]))


@activity.defn
async def cancel_inventory_lock(lock_id: str) -> None:
    await _http_json(
        "POST",
        f"{_settings().services.inventory_base_url}/locks/{_url_quote(lock_id)}/cancel",
    )


@activity.defn
async def create_payment_bill(order_id: str) -> PaymentBillResult:
    workflow_input = await _workflow_input(order_id)
    response = await _http_json(
        "POST",
        f"{_settings().services.payment_base_url}/bills",
        {
            "order_id": order_id,
            "amount_cent": workflow_input["total_amount_cent"],
            "scenario": workflow_input["scenario"],
        },
    )
    return PaymentBillResult(bill_id=str(response["bill_id"]))


@activity.defn
async def query_payment_bill(bill_id: str) -> str:
    response = await _http_json(
        "GET",
        f"{_settings().services.payment_base_url}/bills/{_url_quote(bill_id)}",
    )
    status = str(response["status"])
    if status == "REFUNDED":
        return PaymentStatus.SUCCEEDED.value
    return status


@activity.defn
async def stock_outbound(order_id: str) -> None:
    await _http_json(
        "POST",
        f"{_settings().services.inventory_base_url}/locks/lock-{_url_quote(order_id)}/outbound",
    )


@activity.defn
async def stock_inbound(order_id: str) -> None:
    workflow_input = await _workflow_input(order_id)
    await _http_json(
        "POST",
        f"{_settings().services.inventory_base_url}/inbound",
        {"order_id": order_id, "items": workflow_input["items"]},
    )


@activity.defn
async def start_logistics(order_id: str, direction: str) -> LogisticsShipmentResult:
    workflow_input = await _workflow_input(order_id)
    direction = _logistics_direction(direction)
    response = await _http_json(
        "POST",
        f"{_settings().services.logistics_base_url}/shipments",
        {
            "order_id": order_id,
            "direction": direction.value,
            "scenario": workflow_input["scenario"],
        },
    )
    await _record_logistics_status(
        str(response.get("order_id") or order_id),
        str(response["shipment_id"]),
        str(response.get("status") or "CREATED"),
    )
    return LogisticsShipmentResult(
        shipment_id=str(response["shipment_id"]),
        direction=LogisticsDirection(str(response["direction"])),
    )


@activity.defn
async def next_logistics_event(
    shipment_id: str, direction: str
) -> LogisticsOutcome:
    response = await _http_json(
        "GET",
        f"{_settings().services.logistics_base_url}/shipments/"
        f"{_url_quote(shipment_id)}/next-event",
    )
    order_id = response.get("order_id")
    status = response.get("status")
    if order_id and status:
        await _record_logistics_status(str(order_id), shipment_id, str(status))
    return LogisticsOutcome(LogisticsEventType(str(response["event_type"])))


@activity.defn
async def rollback_logistics(shipment_id: str) -> None:
    response = await _http_json(
        "POST",
        f"{_settings().services.logistics_base_url}/shipments/"
        f"{_url_quote(shipment_id)}/rollback",
    )
    order_id = response.get("order_id")
    status = response.get("status")
    if order_id and status:
        await _record_logistics_status(str(order_id), shipment_id, str(status))


@activity.defn
async def refund_payment(bill_id: str) -> None:
    await _http_json(
        "POST",
        f"{_settings().services.payment_base_url}/bills/{_url_quote(bill_id)}/refunds",
    )


async def _workflow_input(order_id: str) -> dict[str, Any]:
    return await _http_json(
        "GET",
        f"{_settings().services.api_base_url}/internal/orders/{_url_quote(order_id)}/workflow-input",
    )


async def _record_logistics_status(order_id: str, shipment_id: str, status: str) -> None:
    await _http_json(
        "POST",
        f"{_settings().services.api_base_url}/internal/orders/{_url_quote(order_id)}/logistics",
        {"shipment_id": shipment_id, "status": status},
    )


async def _http_json(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    import asyncio

    return await asyncio.to_thread(_sync_http_json, method, url, payload)


def _sync_http_json(
    method: str,
    url: str,
    payload: dict[str, Any] | None,
) -> dict[str, Any]:
    import json
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen

    body = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(
        url,
        data=body,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=5) as response:
            raw_body = response.read().decode("utf-8")
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{method} {url} failed with HTTP {exc.code}: {detail}") from exc
    except URLError as exc:
        raise RuntimeError(f"{method} {url} failed: {exc}") from exc
    if not raw_body:
        return {}
    return json.loads(raw_body)


def _url_quote(value: str) -> str:
    from urllib.parse import quote

    return quote(value, safe="")


def _settings() -> AppSettings:
    return AppSettings.from_mapping()


def _order_state(state: OrderState | str) -> OrderState:
    if isinstance(state, OrderState):
        return state
    return OrderState(state)


def _logistics_direction(direction: LogisticsDirection | str) -> LogisticsDirection:
    if isinstance(direction, LogisticsDirection):
        return direction
    return LogisticsDirection(direction)
