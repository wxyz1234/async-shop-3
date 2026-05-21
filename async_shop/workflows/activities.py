from collections import deque
from datetime import timedelta
from typing import Deque, List, Optional, Protocol

from async_shop.workflows.compat import activity, workflow
from async_shop.workflows.models import (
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
        self.payment_queries: Deque[PaymentStatus] = deque(payment_queries or [PaymentStatus.SUCCEEDED])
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
            args=[order_id, state],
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
        return await workflow.execute_activity(
            query_payment_bill,
            bill_id,
            start_to_close_timeout=timedelta(seconds=30),
        )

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
            args=[order_id, direction],
            start_to_close_timeout=timedelta(seconds=30),
        )

    async def next_logistics_event(
        self, shipment_id: str, direction: LogisticsDirection
    ) -> LogisticsOutcome:
        return await workflow.execute_activity(
            next_logistics_event,
            args=[shipment_id, direction],
            start_to_close_timeout=timedelta(seconds=30),
        )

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
async def record_order_state(order_id: str, state: OrderState) -> None:
    raise NotImplementedError("Database activity is implemented by the worker service")


@activity.defn
async def lock_inventory(order_id: str) -> InventoryLockResult:
    raise NotImplementedError("Inventory mock integration belongs to the worker service")


@activity.defn
async def cancel_inventory_lock(lock_id: str) -> None:
    raise NotImplementedError("Inventory mock integration belongs to the worker service")


@activity.defn
async def create_payment_bill(order_id: str) -> PaymentBillResult:
    raise NotImplementedError("Payment mock integration belongs to the worker service")


@activity.defn
async def query_payment_bill(bill_id: str) -> PaymentStatus:
    raise NotImplementedError("Payment mock integration belongs to the worker service")


@activity.defn
async def stock_outbound(order_id: str) -> None:
    raise NotImplementedError("Inventory mock integration belongs to the worker service")


@activity.defn
async def stock_inbound(order_id: str) -> None:
    raise NotImplementedError("Inventory mock integration belongs to the worker service")


@activity.defn
async def start_logistics(order_id: str, direction: LogisticsDirection) -> LogisticsShipmentResult:
    raise NotImplementedError("Logistics mock integration belongs to the worker service")


@activity.defn
async def next_logistics_event(
    shipment_id: str, direction: LogisticsDirection
) -> LogisticsOutcome:
    raise NotImplementedError("Logistics mock integration belongs to the worker service")


@activity.defn
async def rollback_logistics(shipment_id: str) -> None:
    raise NotImplementedError("Logistics mock integration belongs to the worker service")


@activity.defn
async def refund_payment(bill_id: str) -> None:
    raise NotImplementedError("Payment mock integration belongs to the worker service")
