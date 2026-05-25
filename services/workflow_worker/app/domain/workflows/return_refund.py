from typing import List, Optional

from services.workflow_worker.app.application.activities import ActivityGateway, TemporalActivityGateway
from services.workflow_worker.app.domain.workflows.compat import workflow
from async_shop_shared.workflows.models import (
    LogisticsDirection,
    LogisticsEventType,
    OrderState,
    ReturnCommand,
    WorkflowResult,
)


@workflow.defn
class ReturnRefundWorkflow:
    def __init__(self):
        self._history: List[OrderState] = []
        self._return_logistics_event: Optional[LogisticsEventType] = None

    @workflow.signal
    def logistics_event_received(self, event_type: LogisticsEventType) -> None:
        self._return_logistics_event = event_type

    @workflow.query
    def current_order_state(self) -> Optional[OrderState]:
        if not self._history:
            return None
        return self._history[-1]

    @workflow.run
    async def run(
        self,
        command: ReturnCommand,
        activities: Optional[ActivityGateway] = None,
    ) -> WorkflowResult:
        if isinstance(command, dict):
            command = ReturnCommand(**command)
        activity_gateway = activities or TemporalActivityGateway()

        await self._transition(activity_gateway, command.order_id, OrderState.RETURN_REQUESTED)
        return_shipment = await activity_gateway.start_logistics(
            command.order_id,
            LogisticsDirection.RETURN,
        )
        await self._transition(activity_gateway, command.order_id, OrderState.RETURN_SHIPPING)
        await self._await_return_delivery(
            activity_gateway,
            return_shipment.shipment_id,
            command.logistics_event_limit,
        )
        await self._transition(activity_gateway, command.order_id, OrderState.RETURN_DELIVERED)
        await activity_gateway.stock_inbound(command.order_id)
        await self._transition(activity_gateway, command.order_id, OrderState.STOCK_INBOUND)
        await self._transition(activity_gateway, command.order_id, OrderState.REFUNDING)
        await activity_gateway.refund_payment(command.bill_id)
        await self._transition(activity_gateway, command.order_id, OrderState.REFUND_COMPLETED)
        return WorkflowResult(
            order_id=command.order_id,
            final_state=self._history[-1],
            state_history=list(self._history),
            bill_id=command.bill_id,
            shipment_id=return_shipment.shipment_id,
        )

    async def _transition(
        self,
        activities: ActivityGateway,
        order_id: str,
        state: OrderState,
    ) -> None:
        self._history.append(state)
        await activities.record_order_state(order_id, state)

    async def _await_return_delivery(
        self,
        activities: ActivityGateway,
        shipment_id: str,
        event_limit: int,
    ) -> None:
        for _ in range(max(1, event_limit)):
            if self._return_logistics_event == LogisticsEventType.RETURN_DELIVERED:
                return
            outcome = await activities.next_logistics_event(
                shipment_id,
                LogisticsDirection.RETURN,
            )
            if outcome.event_type == LogisticsEventType.ROUTE_UPDATED:
                continue
            if outcome.event_type == LogisticsEventType.RETURN_DELIVERED:
                return
        return
