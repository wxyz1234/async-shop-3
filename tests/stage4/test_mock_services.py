import asyncio
import unittest

from services.inventory_mock.app import main as inventory_app
from services.logistics_mock.app import main as logistics_app
from services.payment_mock.app import main as payment_app
from services.inventory_mock.app.domain.service import InsufficientStock, InventoryMockService
from services.logistics_mock.app.domain.service import (
    LogisticsDirection,
    LogisticsEventType,
    LogisticsMockService,
)
from services.payment_mock.app.domain.service import PaymentMockService, PaymentStatus
from async_shop_shared.mocks.profile import (
    BusinessFailureError,
    MockFailureError,
    MockProfile,
    MockTimeoutError,
)
from tests.stage4.test_mock_postgres_persistence import (
    FakeInventoryStore,
    FakeLogisticsStore,
    FakePaymentStore,
)


class InventoryMockServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_inventory_lock_cancel_outbound_and_inbound_move_stock(self):
        service = InventoryMockService(FakeInventoryStore())
        await service.seed("sku-1", 10)

        lock = await service.lock_stock(
            order_id="order-1",
            items={"sku-1": 3},
            idempotency_key="lock-order-1",
        )

        self.assertEqual("lock-order-1", lock.lock_id)
        self.assertEqual(7, (await service.stock_of("sku-1")).available)
        self.assertEqual(3, (await service.stock_of("sku-1")).locked)

        cancelled = await service.cancel_lock("lock-order-1")

        self.assertTrue(cancelled.cancelled)
        self.assertEqual(10, (await service.stock_of("sku-1")).available)
        self.assertEqual(0, (await service.stock_of("sku-1")).locked)

        relock = await service.lock_stock(
            order_id="order-1",
            items={"sku-1": 4},
            idempotency_key="lock-order-1-retry",
        )
        outbound = await service.outbound(relock.lock_id)

        self.assertTrue(outbound.outbound)
        self.assertEqual(6, (await service.stock_of("sku-1")).on_hand)
        self.assertEqual(6, (await service.stock_of("sku-1")).available)
        self.assertEqual(0, (await service.stock_of("sku-1")).locked)

        inbound = await service.inbound(order_id="order-1", items={"sku-1": 2})

        self.assertTrue(inbound.inbound)
        self.assertEqual(8, (await service.stock_of("sku-1")).on_hand)
        self.assertEqual(8, (await service.stock_of("sku-1")).available)

    async def test_inventory_lock_rejects_insufficient_available_stock(self):
        service = InventoryMockService(FakeInventoryStore())
        await service.seed("sku-1", 1)

        with self.assertRaises(InsufficientStock):
            await service.lock_stock(
                order_id="order-1",
                items={"sku-1": 2},
                idempotency_key="lock-order-1",
            )


class PaymentMockServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_payment_bill_can_be_created_queried_cancelled_and_refunded(self):
        service = PaymentMockService(FakePaymentStore())

        bill = await service.create_bill(
            order_id="order-1",
            amount_cents=1299,
            idempotency_key="bill-order-1",
        )

        self.assertEqual("bill-order-1", bill.bill_id)
        self.assertEqual(PaymentStatus.PENDING, bill.status)
        self.assertEqual(PaymentStatus.PENDING, (await service.query_bill(bill.bill_id)).status)

        cancelled = await service.cancel_bill(bill.bill_id)
        self.assertEqual(PaymentStatus.CANCELLED, cancelled.status)

        paid = await service.create_bill(
            order_id="order-2",
            amount_cents=2599,
            idempotency_key="bill-order-2",
        )
        await service.mark_paid(paid.bill_id)
        refund = await service.refund_bill(paid.bill_id, idempotency_key="refund-order-2")

        self.assertEqual("refund-order-2", refund.refund_id)
        self.assertEqual(PaymentStatus.REFUNDED, (await service.query_bill(paid.bill_id)).status)

    async def test_payment_callback_plan_models_drop_duplicates_and_delay(self):
        service = PaymentMockService(
            FakePaymentStore(),
            profile=MockProfile(
                average_delay_ms=50,
                random_delay_ms=0,
                payment_callback_drop_rate=0.0,
                payment_callback_duplicate_rate=1.0,
            )
        )
        bill = await service.create_bill(
            order_id="order-1",
            amount_cents=1299,
            idempotency_key="bill-order-1",
        )

        plan = await service.plan_callback(bill.bill_id, PaymentStatus.SUCCEEDED)

        self.assertFalse(plan.dropped)
        self.assertEqual(2, plan.delivery_count)
        self.assertEqual(50, plan.delay_ms)
        self.assertEqual(PaymentStatus.SUCCEEDED, plan.status)

        dropping = PaymentMockService(
            FakePaymentStore(),
            profile=MockProfile(
                payment_callback_drop_rate=1.0,
                payment_callback_duplicate_rate=1.0,
            )
        )
        dropped_bill = await dropping.create_bill(
            order_id="order-2",
            amount_cents=999,
            idempotency_key="bill-order-2",
        )

        dropped_plan = await dropping.plan_callback(dropped_bill.bill_id, PaymentStatus.FAILED)

        self.assertTrue(dropped_plan.dropped)
        self.assertEqual(0, dropped_plan.delivery_count)


class LogisticsMockServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_logistics_records_outbound_rollback_and_return_events(self):
        service = LogisticsMockService(FakeLogisticsStore())

        outbound = await service.create_shipment("order-1", LogisticsDirection.OUTBOUND)
        await service.receive_goods(outbound.shipment_id)
        await service.update_route(outbound.shipment_id, "上海分拣中心")
        delivered = await service.deliver(outbound.shipment_id)

        self.assertEqual(LogisticsEventType.USER_RECEIVED, delivered.event_type)

        rollback = await service.create_shipment("order-1", LogisticsDirection.ROLLBACK)
        await service.receive_goods(rollback.shipment_id)
        returned = await service.return_to_warehouse(rollback.shipment_id)

        self.assertEqual(LogisticsEventType.WAREHOUSE_RECEIVED, returned.event_type)

        reverse = await service.create_shipment("order-1", LogisticsDirection.RETURN)
        await service.receive_goods(reverse.shipment_id)
        await service.update_route(reverse.shipment_id, "退货运输中")
        reverse_returned = await service.return_to_warehouse(reverse.shipment_id)

        self.assertEqual(LogisticsDirection.RETURN, reverse.direction)
        self.assertEqual(LogisticsEventType.WAREHOUSE_RECEIVED, reverse_returned.event_type)
        self.assertEqual(
            [
                LogisticsEventType.RECEIVED,
                LogisticsEventType.ROUTE_UPDATED,
                LogisticsEventType.USER_RECEIVED,
            ],
            [event.event_type for event in await service.events_for(outbound.shipment_id)],
        )

    async def test_next_logistics_event_advances_and_records_process_status(self):
        service = LogisticsMockService(FakeLogisticsStore())
        shipment = await service.create_shipment("order-1", LogisticsDirection.OUTBOUND)

        first = await service.next_event(shipment.shipment_id)
        second = await service.next_event(shipment.shipment_id)
        third = await service.next_event(shipment.shipment_id)

        self.assertEqual(LogisticsEventType.RECEIVED, first.event_type)
        self.assertEqual(LogisticsEventType.ROUTE_UPDATED, second.event_type)
        self.assertEqual(LogisticsEventType.USER_RECEIVED, third.event_type)
        self.assertEqual(
            [
                LogisticsEventType.RECEIVED,
                LogisticsEventType.ROUTE_UPDATED,
                LogisticsEventType.USER_RECEIVED,
            ],
            [event.event_type for event in await service.events_for(shipment.shipment_id)],
        )


class MockProfileTests(unittest.IsolatedAsyncioTestCase):
    async def test_profile_applies_delay_timeout_failures_and_business_failures(self):
        no_delay = MockProfile(average_delay_ms=0, random_delay_ms=0)
        await no_delay.apply()

        with self.assertRaises(MockFailureError):
            await MockProfile(failure_rate=1.0).apply()

        with self.assertRaises(MockTimeoutError):
            await asyncio.wait_for(MockProfile(timeout_rate=1.0).apply(), timeout=0.01)

        with self.assertRaises(BusinessFailureError):
            await MockProfile(business_failure_rate=1.0).apply()


class MockAppProfileTests(unittest.TestCase):
    def test_mock_apps_expose_get_and_put_profile_helpers(self):
        for app_module in [inventory_app, payment_app, logistics_app]:
            with self.subTest(app_module=app_module.__name__):
                updated = app_module.put_profile(
                    {
                        "average_delay_ms": 25,
                        "random_delay_ms": 10,
                        "failure_rate": 0.2,
                        "timeout_rate": 0.1,
                        "business_failure_rate": 0.3,
                        "payment_callback_drop_rate": 0.4,
                        "payment_callback_duplicate_rate": 0.5,
                    }
                )

                self.assertEqual(25, updated["average_delay_ms"])
                self.assertEqual(10, updated["random_delay_ms"])
                self.assertEqual(0.2, updated["failure_rate"])
                self.assertEqual(0.1, updated["timeout_rate"])
                self.assertEqual(0.3, updated["business_failure_rate"])
                self.assertEqual(0.4, updated["payment_callback_drop_rate"])
                self.assertEqual(0.5, updated["payment_callback_duplicate_rate"])
                self.assertEqual(updated, app_module.get_profile())


if __name__ == "__main__":
    unittest.main()
