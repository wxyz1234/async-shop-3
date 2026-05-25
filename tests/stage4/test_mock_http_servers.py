import asyncio
import unittest

from services.inventory_mock.app.main import InventoryMockHttpApi
from services.inventory_mock.app.domain.service import InventoryMockService
from services.logistics_mock.app.main import LogisticsMockHttpApi
from services.logistics_mock.app.domain.service import LogisticsMockService
from services.payment_mock.app.main import PaymentMockHttpApi
from services.payment_mock.app.domain.service import PaymentMockService
from tests.stage4.test_mock_postgres_persistence import (
    FakeInventoryStore,
    FakeLogisticsStore,
    FakePaymentStore,
)


class MockHttpServerContractTests(unittest.TestCase):
    def test_inventory_http_api_locks_cancels_outbounds_and_logs(self):
        api = InventoryMockHttpApi(InventoryMockService(FakeInventoryStore()))

        locked = asyncio.run(api.lock({"order_id": "order-1", "items": {"sku-1": 1}}))
        cancelled = asyncio.run(api.cancel_lock(locked["lock_id"]))
        relocked = asyncio.run(api.lock({"order_id": "order-2", "items": {"sku-2": 1}}))
        asyncio.run(api.outbound(relocked["lock_id"]))

        self.assertEqual("lock-order-1", locked["lock_id"])
        self.assertTrue(cancelled["cancelled"])
        self.assertEqual(
            ["lock-order-1"],
            asyncio.run(api.activity_log("order-1"))["cancelled_inventory_locks"],
        )
        self.assertEqual(["order-2"], asyncio.run(api.activity_log("order-2"))["outbound_orders"])

    def test_payment_http_api_creates_queries_refunds_and_logs(self):
        api = PaymentMockHttpApi(PaymentMockService(FakePaymentStore()))

        bill = asyncio.run(
            api.create_bill({"order_id": "order-1", "amount_cent": 1299, "scenario": "normal"})
        )
        queried = asyncio.run(api.query_bill(bill["bill_id"]))
        refund = asyncio.run(api.refund_bill(bill["bill_id"]))

        self.assertEqual("bill-order-1", bill["bill_id"])
        self.assertEqual("SUCCEEDED", queried["status"])
        self.assertEqual("REFUNDED", refund["status"])
        self.assertEqual(
            ["order-1"],
            asyncio.run(api.activity_log("order-1"))["created_payment_bills"],
        )
        self.assertEqual(
            ["bill-order-1"],
            asyncio.run(api.activity_log("order-1"))["refunded_bills"],
        )

    def test_logistics_http_api_starts_next_event_rolls_back_and_logs(self):
        api = LogisticsMockHttpApi(LogisticsMockService(FakeLogisticsStore()))

        shipment = asyncio.run(
            api.create_shipment(
                {"order_id": "order-1", "direction": "OUTBOUND", "scenario": "shipping_cancel"}
            )
        )
        first = asyncio.run(api.next_event(shipment["shipment_id"]))
        outcome = asyncio.run(api.next_event(shipment["shipment_id"]))
        asyncio.run(api.rollback(shipment["shipment_id"]))

        self.assertEqual("ship-order-1-outbound", shipment["shipment_id"])
        self.assertEqual("ROUTE_UPDATED", first["event_type"])
        self.assertEqual("RECEIVED", first["status"])
        self.assertEqual("USER_CANCELLED", outcome["event_type"])
        self.assertEqual("ROLLED_BACK", outcome["status"])
        self.assertEqual("order-1", outcome["order_id"])
        self.assertEqual(
            ["OUTBOUND"],
            asyncio.run(api.activity_log("order-1"))["started_shipments"],
        )
        self.assertEqual(
            ["ship-order-1-outbound"],
            asyncio.run(api.activity_log("order-1"))["rolled_back_shipments"],
        )


if __name__ == "__main__":
    unittest.main()
