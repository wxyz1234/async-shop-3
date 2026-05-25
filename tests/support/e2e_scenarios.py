from dataclasses import dataclass
from typing import List

from services.workflow_worker.app.application.activities import ScriptedActivityGateway
from async_shop_shared.workflows.models import (
    InventoryLockResult,
    LogisticsDirection,
    LogisticsEventType,
    LogisticsOutcome,
    OrderCommand,
    OrderState,
    PaymentBillResult,
    PaymentStatus,
    ReturnCommand,
)
from services.workflow_worker.app.domain.workflows.order import OrderWorkflow
from services.workflow_worker.app.domain.workflows.return_refund import ReturnRefundWorkflow


@dataclass(frozen=True)
class ActivityLog:
    cancelled_inventory_locks: List[str]
    created_payment_bills: List[str]
    outbound_orders: List[str]
    inbound_orders: List[str]
    started_shipments: List[LogisticsDirection]
    rolled_back_shipments: List[str]
    refunded_bills: List[str]

    @classmethod
    def from_gateway(cls, gateway: ScriptedActivityGateway) -> "ActivityLog":
        return cls(
            cancelled_inventory_locks=list(gateway.cancelled_inventory_locks),
            created_payment_bills=list(gateway.created_payment_bills),
            outbound_orders=list(gateway.outbound_orders),
            inbound_orders=list(gateway.inbound_orders),
            started_shipments=list(gateway.started_shipments),
            rolled_back_shipments=list(gateway.rolled_back_shipments),
            refunded_bills=list(gateway.refunded_bills),
        )


@dataclass(frozen=True)
class E2EWorkflowResult:
    final_state: OrderState
    state_history: List[OrderState]
    activity_log: ActivityLog
    bill_id: str | None = None
    shipment_id: str | None = None
    reason: str | None = None


class OrderWorkflowScenarioRunner:
    async def order_completes_normally(self, order_id: str) -> E2EWorkflowResult:
        gateway = ScriptedActivityGateway(
            inventory_lock=InventoryLockResult(success=True, lock_id=f"lock-{order_id}"),
            payment_bill=PaymentBillResult(bill_id=f"bill-{order_id}"),
            payment_queries=[PaymentStatus.SUCCEEDED],
            logistics_events=[
                LogisticsOutcome(LogisticsEventType.ROUTE_UPDATED),
                LogisticsOutcome(LogisticsEventType.DELIVERED),
            ],
        )

        result = await OrderWorkflow().run(OrderCommand(order_id=order_id), gateway)

        return _with_activity_log(result, gateway)

    async def completed_order_return_refunds(
        self,
        order_id: str,
        bill_id: str,
    ) -> E2EWorkflowResult:
        gateway = ScriptedActivityGateway(
            payment_bill=PaymentBillResult(bill_id=bill_id),
            logistics_events=[
                LogisticsOutcome(LogisticsEventType.ROUTE_UPDATED),
                LogisticsOutcome(LogisticsEventType.RETURN_DELIVERED),
            ],
        )

        result = await ReturnRefundWorkflow().run(
            ReturnCommand(order_id=order_id, bill_id=bill_id),
            gateway,
        )

        return _with_activity_log(result, gateway)

    async def shipping_cancel_rolls_back_and_refunds(self, order_id: str) -> E2EWorkflowResult:
        gateway = ScriptedActivityGateway(
            inventory_lock=InventoryLockResult(success=True, lock_id=f"lock-{order_id}"),
            payment_bill=PaymentBillResult(bill_id=f"bill-{order_id}"),
            payment_queries=[PaymentStatus.SUCCEEDED],
            logistics_events=[LogisticsOutcome(LogisticsEventType.USER_CANCELLED)],
        )

        result = await OrderWorkflow().run(OrderCommand(order_id=order_id), gateway)

        return _with_activity_log(result, gateway)

    async def payment_failure_releases_inventory(self, order_id: str) -> E2EWorkflowResult:
        gateway = ScriptedActivityGateway(
            inventory_lock=InventoryLockResult(success=True, lock_id=f"lock-{order_id}"),
            payment_bill=PaymentBillResult(bill_id=f"bill-{order_id}"),
            payment_queries=[PaymentStatus.FAILED],
        )

        result = await OrderWorkflow().run(OrderCommand(order_id=order_id), gateway)

        return _with_activity_log(result, gateway)

    async def inventory_lock_failure_skips_payment(self, order_id: str) -> E2EWorkflowResult:
        gateway = ScriptedActivityGateway(
            inventory_lock=InventoryLockResult(success=False, reason="sold out")
        )

        result = await OrderWorkflow().run(OrderCommand(order_id=order_id), gateway)

        return _with_activity_log(result, gateway)

    async def payment_callback_loss_falls_back_to_bill_query(
        self,
        order_id: str,
    ) -> E2EWorkflowResult:
        gateway = ScriptedActivityGateway(
            inventory_lock=InventoryLockResult(success=True, lock_id=f"lock-{order_id}"),
            payment_bill=PaymentBillResult(bill_id=f"bill-{order_id}"),
            payment_queries=[PaymentStatus.PENDING, PaymentStatus.SUCCEEDED],
            logistics_events=[LogisticsOutcome(LogisticsEventType.DELIVERED)],
        )

        result = await OrderWorkflow().run(
            OrderCommand(order_id=order_id, payment_poll_limit=2),
            gateway,
        )

        return _with_activity_log(result, gateway)


def _with_activity_log(result, gateway: ScriptedActivityGateway) -> E2EWorkflowResult:
    return E2EWorkflowResult(
        final_state=result.final_state,
        state_history=list(result.state_history),
        activity_log=ActivityLog.from_gateway(gateway),
        bill_id=result.bill_id,
        shipment_id=result.shipment_id,
        reason=result.reason,
    )
