import unittest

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


class OrderWorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def test_order_completes_after_payment_and_delivery(self):
        activities = ScriptedActivityGateway(
            inventory_lock=InventoryLockResult(success=True, lock_id="lock-1"),
            payment_bill=PaymentBillResult(bill_id="bill-1"),
            payment_queries=[PaymentStatus.SUCCEEDED],
            logistics_events=[
                LogisticsOutcome(LogisticsEventType.ROUTE_UPDATED),
                LogisticsOutcome(LogisticsEventType.DELIVERED),
            ],
        )

        result = await OrderWorkflow().run(OrderCommand(order_id="order-1"), activities)

        self.assertEqual(OrderState.COMPLETED, result.final_state)
        self.assertEqual(
            [
                OrderState.CREATED,
                OrderState.INVENTORY_LOCKED,
                OrderState.PAYMENT_PENDING,
                OrderState.PAID,
                OrderState.STOCK_OUTBOUND,
                OrderState.SHIPPING,
                OrderState.DELIVERED,
                OrderState.COMPLETED,
            ],
            result.state_history,
        )
        self.assertEqual([LogisticsDirection.OUTBOUND], activities.started_shipments)
        self.assertEqual([], activities.cancelled_inventory_locks)
        self.assertEqual([], activities.refunded_bills)

    async def test_payment_failure_releases_inventory_and_ends_order(self):
        activities = ScriptedActivityGateway(
            inventory_lock=InventoryLockResult(success=True, lock_id="lock-1"),
            payment_bill=PaymentBillResult(bill_id="bill-1"),
            payment_queries=[PaymentStatus.FAILED],
        )

        result = await OrderWorkflow().run(OrderCommand(order_id="order-2"), activities)

        self.assertEqual(OrderState.PAYMENT_FAILED, result.final_state)
        self.assertIn(OrderState.PAYMENT_PENDING, result.state_history)
        self.assertEqual(["lock-1"], activities.cancelled_inventory_locks)
        self.assertEqual([], activities.outbound_orders)
        self.assertEqual([], activities.started_shipments)

    async def test_inventory_lock_failure_ends_order_without_payment(self):
        activities = ScriptedActivityGateway(
            inventory_lock=InventoryLockResult(success=False, reason="sold out")
        )

        result = await OrderWorkflow().run(OrderCommand(order_id="order-3"), activities)

        self.assertEqual(OrderState.INVENTORY_LOCK_FAILED, result.final_state)
        self.assertEqual(
            [OrderState.CREATED, OrderState.INVENTORY_LOCK_FAILED],
            result.state_history,
        )
        self.assertEqual([], activities.created_payment_bills)
        self.assertEqual([], activities.started_shipments)

    async def test_shipping_cancel_rolls_back_logistics_inbounds_stock_and_refunds(self):
        activities = ScriptedActivityGateway(
            inventory_lock=InventoryLockResult(success=True, lock_id="lock-1"),
            payment_bill=PaymentBillResult(bill_id="bill-1"),
            payment_queries=[PaymentStatus.SUCCEEDED],
            logistics_events=[LogisticsOutcome(LogisticsEventType.USER_CANCELLED)],
        )

        result = await OrderWorkflow().run(OrderCommand(order_id="order-4"), activities)

        self.assertEqual(OrderState.REFUND_COMPLETED, result.final_state)
        self.assertEqual(
            [
                OrderState.CREATED,
                OrderState.INVENTORY_LOCKED,
                OrderState.PAYMENT_PENDING,
                OrderState.PAID,
                OrderState.STOCK_OUTBOUND,
                OrderState.SHIPPING,
                OrderState.CANCEL_REQUESTED,
                OrderState.LOGISTICS_ROLLING_BACK,
                OrderState.RETURNED_TO_WAREHOUSE,
                OrderState.STOCK_INBOUND,
                OrderState.REFUNDING,
                OrderState.REFUND_COMPLETED,
            ],
            result.state_history,
        )
        self.assertEqual([LogisticsDirection.OUTBOUND], activities.started_shipments)
        self.assertEqual(["ship-order-4-outbound"], activities.rolled_back_shipments)
        self.assertEqual(["order-4"], activities.inbound_orders)
        self.assertEqual(["bill-1"], activities.refunded_bills)

    async def test_completed_order_return_uses_reverse_logistics_stock_inbound_and_refund(self):
        activities = ScriptedActivityGateway(
            payment_bill=PaymentBillResult(bill_id="bill-1"),
            logistics_events=[
                LogisticsOutcome(LogisticsEventType.ROUTE_UPDATED),
                LogisticsOutcome(LogisticsEventType.RETURN_DELIVERED),
            ],
        )

        result = await ReturnRefundWorkflow().run(
            ReturnCommand(order_id="order-5", bill_id="bill-1"), activities
        )

        self.assertEqual(OrderState.REFUND_COMPLETED, result.final_state)
        self.assertEqual(
            [
                OrderState.RETURN_REQUESTED,
                OrderState.RETURN_SHIPPING,
                OrderState.RETURN_DELIVERED,
                OrderState.STOCK_INBOUND,
                OrderState.REFUNDING,
                OrderState.REFUND_COMPLETED,
            ],
            result.state_history,
        )
        self.assertEqual([LogisticsDirection.RETURN], activities.started_shipments)
        self.assertEqual(["order-5"], activities.inbound_orders)
        self.assertEqual(["bill-1"], activities.refunded_bills)


if __name__ == "__main__":
    unittest.main()
