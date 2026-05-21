from typing import List, Optional

from async_shop.workflows.activities import ActivityGateway, TemporalActivityGateway
from async_shop.workflows.compat import workflow
from async_shop.workflows.models import (
    LogisticsDirection,
    LogisticsEventType,
    OrderCommand,
    OrderState,
    PaymentStatus,
    WorkflowResult,
)


@workflow.defn
class OrderWorkflow:
    def __init__(self):
        self._history: List[OrderState] = []
        self._payment_status: Optional[PaymentStatus] = None
        self._cancel_requested = False
        self._logistics_event: Optional[LogisticsEventType] = None

    @workflow.signal
    def payment_callback_received(self, status: PaymentStatus) -> None:
        self._payment_status = status

    @workflow.signal
    def cancel_requested(self) -> None:
        self._cancel_requested = True

    @workflow.signal
    def logistics_event_received(self, event_type: LogisticsEventType) -> None:
        self._logistics_event = event_type

    @workflow.query
    def current_order_state(self) -> Optional[OrderState]:
        if not self._history:
            return None
        return self._history[-1]

    @workflow.run
    async def run(
        self,
        command: OrderCommand,
        activities: Optional[ActivityGateway] = None,
    ) -> WorkflowResult:
        activity_gateway = activities or TemporalActivityGateway()

        await self._transition(activity_gateway, command.order_id, OrderState.CREATED)
        inventory = await activity_gateway.lock_inventory(command.order_id)
        if not inventory.success:
            await self._transition(
                activity_gateway, command.order_id, OrderState.INVENTORY_LOCK_FAILED
            )
            return self._result(command.order_id, reason=inventory.reason)

        await self._transition(activity_gateway, command.order_id, OrderState.INVENTORY_LOCKED)
        payment_bill = await activity_gateway.create_payment_bill(command.order_id)
        await self._transition(activity_gateway, command.order_id, OrderState.PAYMENT_PENDING)

        payment_status = await self._await_payment_status(
            activity_gateway,
            payment_bill.bill_id,
            command.payment_poll_limit,
        )
        if payment_status != PaymentStatus.SUCCEEDED:
            if inventory.lock_id is not None:
                await activity_gateway.cancel_inventory_lock(inventory.lock_id)
            await self._transition(activity_gateway, command.order_id, OrderState.PAYMENT_FAILED)
            return self._result(command.order_id, bill_id=payment_bill.bill_id)

        await self._transition(activity_gateway, command.order_id, OrderState.PAID)
        await activity_gateway.stock_outbound(command.order_id)
        await self._transition(activity_gateway, command.order_id, OrderState.STOCK_OUTBOUND)

        outbound_shipment = await activity_gateway.start_logistics(
            command.order_id,
            LogisticsDirection.OUTBOUND,
        )
        await self._transition(activity_gateway, command.order_id, OrderState.SHIPPING)

        logistics_outcome = await self._await_outbound_logistics(
            activity_gateway,
            outbound_shipment.shipment_id,
            command.logistics_event_limit,
        )
        if logistics_outcome == LogisticsEventType.USER_CANCELLED:
            await self._refund_after_shipping_cancel(
                activity_gateway,
                command.order_id,
                outbound_shipment.shipment_id,
                payment_bill.bill_id,
            )
            return self._result(
                command.order_id,
                bill_id=payment_bill.bill_id,
                shipment_id=outbound_shipment.shipment_id,
            )

        await self._transition(activity_gateway, command.order_id, OrderState.DELIVERED)
        await self._transition(activity_gateway, command.order_id, OrderState.COMPLETED)
        return self._result(
            command.order_id,
            bill_id=payment_bill.bill_id,
            shipment_id=outbound_shipment.shipment_id,
        )

    async def _transition(
        self,
        activities: ActivityGateway,
        order_id: str,
        state: OrderState,
    ) -> None:
        self._history.append(state)
        await activities.record_order_state(order_id, state)

    async def _await_payment_status(
        self,
        activities: ActivityGateway,
        bill_id: str,
        poll_limit: int,
    ) -> PaymentStatus:
        for _ in range(max(1, poll_limit)):
            if self._payment_status in {PaymentStatus.SUCCEEDED, PaymentStatus.FAILED}:
                return self._payment_status
            queried_status = await activities.query_payment_bill(bill_id)
            if queried_status in {PaymentStatus.SUCCEEDED, PaymentStatus.FAILED}:
                return queried_status
        return PaymentStatus.FAILED

    async def _await_outbound_logistics(
        self,
        activities: ActivityGateway,
        shipment_id: str,
        event_limit: int,
    ) -> LogisticsEventType:
        for _ in range(max(1, event_limit)):
            if self._cancel_requested:
                return LogisticsEventType.USER_CANCELLED
            if self._logistics_event in {
                LogisticsEventType.DELIVERED,
                LogisticsEventType.USER_CANCELLED,
            }:
                return self._logistics_event
            outcome = await activities.next_logistics_event(
                shipment_id,
                LogisticsDirection.OUTBOUND,
            )
            if outcome.event_type == LogisticsEventType.ROUTE_UPDATED:
                continue
            return outcome.event_type
        return LogisticsEventType.USER_CANCELLED

    async def _refund_after_shipping_cancel(
        self,
        activities: ActivityGateway,
        order_id: str,
        shipment_id: str,
        bill_id: str,
    ) -> None:
        await self._transition(activities, order_id, OrderState.CANCEL_REQUESTED)
        await self._transition(activities, order_id, OrderState.LOGISTICS_ROLLING_BACK)
        await activities.rollback_logistics(shipment_id)
        await self._transition(activities, order_id, OrderState.RETURNED_TO_WAREHOUSE)
        await activities.stock_inbound(order_id)
        await self._transition(activities, order_id, OrderState.STOCK_INBOUND)
        await self._transition(activities, order_id, OrderState.REFUNDING)
        await activities.refund_payment(bill_id)
        await self._transition(activities, order_id, OrderState.REFUND_COMPLETED)

    def _result(
        self,
        order_id: str,
        bill_id: Optional[str] = None,
        shipment_id: Optional[str] = None,
        reason: Optional[str] = None,
    ) -> WorkflowResult:
        return WorkflowResult(
            order_id=order_id,
            final_state=self._history[-1],
            state_history=list(self._history),
            bill_id=bill_id,
            shipment_id=shipment_id,
            reason=reason,
        )
