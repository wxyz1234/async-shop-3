import unittest

from async_shop_shared.workflows.models import OrderState
from tests.support.e2e_scenarios import OrderWorkflowScenarioRunner


class OrderWorkflowE2ETests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.runner = OrderWorkflowScenarioRunner()

    async def test_feature_scenario_order_completes_normally(self):
        result = await self.runner.order_completes_normally("e2e-order-1")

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
        self.assertEqual(["e2e-order-1"], result.activity_log.outbound_orders)
        self.assertEqual([], result.activity_log.refunded_bills)

    async def test_feature_scenario_completed_order_return_refunds(self):
        result = await self.runner.completed_order_return_refunds(
            "e2e-order-2",
            bill_id="bill-e2e-order-2",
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
        self.assertEqual(["e2e-order-2"], result.activity_log.inbound_orders)
        self.assertEqual(["bill-e2e-order-2"], result.activity_log.refunded_bills)

    async def test_feature_scenario_shipping_cancel_rolls_back_and_refunds(self):
        result = await self.runner.shipping_cancel_rolls_back_and_refunds("e2e-order-3")

        self.assertEqual(OrderState.REFUND_COMPLETED, result.final_state)
        self.assertIn(OrderState.LOGISTICS_ROLLING_BACK, result.state_history)
        self.assertIn(OrderState.STOCK_INBOUND, result.state_history)
        self.assertEqual(["ship-e2e-order-3-outbound"], result.activity_log.rolled_back_shipments)
        self.assertEqual(["e2e-order-3"], result.activity_log.inbound_orders)
        self.assertEqual(["bill-e2e-order-3"], result.activity_log.refunded_bills)

    async def test_feature_scenario_payment_failure_releases_inventory(self):
        result = await self.runner.payment_failure_releases_inventory("e2e-order-4")

        self.assertEqual(OrderState.PAYMENT_FAILED, result.final_state)
        self.assertEqual(["lock-e2e-order-4"], result.activity_log.cancelled_inventory_locks)
        self.assertEqual([], result.activity_log.outbound_orders)
        self.assertEqual([], result.activity_log.started_shipments)

    async def test_feature_scenario_inventory_lock_failure_skips_payment(self):
        result = await self.runner.inventory_lock_failure_skips_payment("e2e-order-5")

        self.assertEqual(OrderState.INVENTORY_LOCK_FAILED, result.final_state)
        self.assertEqual(
            [OrderState.CREATED, OrderState.INVENTORY_LOCK_FAILED],
            result.state_history,
        )
        self.assertEqual([], result.activity_log.created_payment_bills)
        self.assertEqual([], result.activity_log.started_shipments)

    async def test_payment_callback_loss_falls_back_to_bill_query(self):
        result = await self.runner.payment_callback_loss_falls_back_to_bill_query("e2e-order-6")

        self.assertEqual(OrderState.COMPLETED, result.final_state)
        self.assertIn(OrderState.PAYMENT_PENDING, result.state_history)
        self.assertIn(OrderState.PAID, result.state_history)
        self.assertEqual([], result.activity_log.cancelled_inventory_locks)


if __name__ == "__main__":
    unittest.main()
