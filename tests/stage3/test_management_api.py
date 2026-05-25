import unittest

from services.management_api.app.main import create_app
from services.management_api.app.application.handlers import ManagementApi
from services.management_api.app.infrastructure.repository import InMemoryOrderRepository
from services.management_api.app.api.routes import route_specs
from services.management_api.app.infrastructure.temporal import FakeTemporalClient
from async_shop_shared.workflows.models import OrderState, PaymentStatus


class ManagementApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.repository = InMemoryOrderRepository()
        self.temporal = FakeTemporalClient()
        self.api = ManagementApi(self.repository, self.temporal)

    async def test_create_order_stores_snapshot_and_starts_order_workflow(self):
        response = await self.api.create_order(
            {
                "user_id": "user-1",
                "merchant_id": "merchant-1",
                "items": [
                    {
                        "product_id": "sku-1",
                        "quantity": 2,
                        "unit_price_cent": 1299,
                        "currency": "CNY",
                    }
                ],
            }
        )

        self.assertEqual("order-000001", response["order_id"])
        self.assertEqual("orders/order-000001", response["workflow_id"])
        self.assertEqual("CREATED", response["state"])
        self.assertEqual(2598, response["total_amount_cent"])
        self.assertEqual(
            [("orders/order-000001", "order-000001")],
            self.temporal.started_order_workflows,
        )

    async def test_get_order_returns_status_history_failure_bill_and_logistics(self):
        await self.repository.save_created_order(
            order_id="order-1",
            user_id="user-1",
            merchant_id="merchant-1",
            items=[
                {
                    "product_id": "sku-1",
                    "quantity": 1,
                    "unit_price_cent": 500,
                    "currency": "CNY",
                }
            ],
            total_amount_cent=500,
            currency="CNY",
            workflow_id="orders/order-1",
        )
        await self.repository.record_state("order-1", OrderState.PAYMENT_PENDING)
        await self.repository.record_payment("order-1", bill_id="bill-1", status=PaymentStatus.FAILED)
        await self.repository.record_failure("order-1", "card declined")
        await self.repository.record_logistics("order-1", shipment_id="ship-1", status="CREATED")

        response = await self.api.get_order("order-1")

        self.assertEqual("order-1", response["order_id"])
        self.assertEqual("PAYMENT_PENDING", response["state"])
        self.assertEqual(["CREATED", "PAYMENT_PENDING"], response["state_history"])
        self.assertEqual("card declined", response["failure_reason"])
        self.assertEqual({"bill_id": "bill-1", "status": "FAILED"}, response["payment"])
        self.assertEqual({"shipment_id": "ship-1", "status": "CREATED"}, response["logistics"])

    async def test_cancel_order_sends_cancel_signal_and_records_requested_state(self):
        await self.repository.save_created_order(
            order_id="order-1",
            user_id="user-1",
            merchant_id="merchant-1",
            items=[
                {
                    "product_id": "sku-1",
                    "quantity": 1,
                    "unit_price_cent": 500,
                    "currency": "CNY",
                }
            ],
            total_amount_cent=500,
            currency="CNY",
            workflow_id="orders/order-1",
        )

        response = await self.api.cancel_order("order-1")

        self.assertEqual({"order_id": "order-1", "state": "CANCEL_REQUESTED"}, response)
        self.assertEqual([("orders/order-1", "cancel_requested", None)], self.temporal.signals)
        snapshot = await self.repository.get_order("order-1")
        self.assertEqual(OrderState.CANCEL_REQUESTED, snapshot.state)

    async def test_create_return_requires_completed_order_and_starts_return_workflow(self):
        await self.repository.save_created_order(
            order_id="order-1",
            user_id="user-1",
            merchant_id="merchant-1",
            items=[
                {
                    "product_id": "sku-1",
                    "quantity": 1,
                    "unit_price_cent": 500,
                    "currency": "CNY",
                }
            ],
            total_amount_cent=500,
            currency="CNY",
            workflow_id="orders/order-1",
        )

        with self.assertRaisesRegex(ValueError, "completed"):
            await self.api.create_return("order-1")

        await self.repository.record_state("order-1", OrderState.COMPLETED)
        await self.repository.record_payment("order-1", bill_id="bill-1", status=PaymentStatus.SUCCEEDED)

        response = await self.api.create_return("order-1")

        self.assertEqual("order-1", response["order_id"])
        self.assertEqual("returns/order-1", response["workflow_id"])
        self.assertEqual("RETURN_REQUESTED", response["state"])
        self.assertEqual(
            [("returns/order-1", "order-1", "bill-1")],
            self.temporal.started_return_workflows,
        )

    async def test_payment_mock_callback_records_payment_and_forwards_signal(self):
        await self.repository.save_created_order(
            order_id="order-1",
            user_id="user-1",
            merchant_id="merchant-1",
            items=[
                {
                    "product_id": "sku-1",
                    "quantity": 1,
                    "unit_price_cent": 500,
                    "currency": "CNY",
                }
            ],
            total_amount_cent=500,
            currency="CNY",
            workflow_id="orders/order-1",
        )

        response = await self.api.receive_payment_callback(
            {"order_id": "order-1", "bill_id": "bill-1", "status": "SUCCEEDED"}
        )

        self.assertEqual({"order_id": "order-1", "accepted": True}, response)
        self.assertEqual(
            [("orders/order-1", "payment_callback_received", PaymentStatus.SUCCEEDED)],
            self.temporal.signals,
        )
        snapshot = await self.repository.get_order("order-1")
        self.assertEqual("bill-1", snapshot.payment["bill_id"])
        self.assertEqual(PaymentStatus.SUCCEEDED, snapshot.payment["status"])

    async def test_internal_workflow_input_returns_order_payload_for_worker(self):
        await self.repository.save_created_order(
            order_id="order-1",
            user_id="user-1",
            merchant_id="merchant-1",
            items=[
                {
                    "product_id": "sku-1",
                    "quantity": 2,
                    "unit_price_cent": 500,
                    "currency": "CNY",
                }
            ],
            total_amount_cent=1000,
            currency="CNY",
            workflow_id="orders/order-1",
        )

        response = await self.api.workflow_input("order-1")

        self.assertEqual("order-1", response["order_id"])
        self.assertEqual(1000, response["total_amount_cent"])
        self.assertEqual({"sku-1": 2}, response["items"])

    async def test_internal_record_order_state_updates_repository_for_worker(self):
        await self.repository.save_created_order(
            order_id="order-1",
            user_id="user-1",
            merchant_id="merchant-1",
            items=[
                {
                    "product_id": "sku-1",
                    "quantity": 1,
                    "unit_price_cent": 500,
                    "currency": "CNY",
                }
            ],
            total_amount_cent=500,
            currency="CNY",
            workflow_id="orders/order-1",
        )

        response = await self.api.record_workflow_state("order-1", "PAYMENT_PENDING")

        self.assertEqual({"order_id": "order-1", "state": "PAYMENT_PENDING"}, response)
        snapshot = await self.repository.get_order("order-1")
        self.assertEqual(OrderState.PAYMENT_PENDING, snapshot.state)

    async def test_internal_record_logistics_updates_order_snapshot_for_worker(self):
        await self.repository.save_created_order(
            order_id="order-1",
            user_id="user-1",
            merchant_id="merchant-1",
            items=[
                {
                    "product_id": "sku-1",
                    "quantity": 1,
                    "unit_price_cent": 500,
                    "currency": "CNY",
                }
            ],
            total_amount_cent=500,
            currency="CNY",
            workflow_id="orders/order-1",
        )

        response = await self.api.record_logistics(
            "order-1",
            {"shipment_id": "ship-order-1-outbound", "status": "RECEIVED"},
        )

        self.assertEqual(
            {
                "order_id": "order-1",
                "shipment_id": "ship-order-1-outbound",
                "status": "RECEIVED",
            },
            response,
        )
        snapshot = await self.repository.get_order("order-1")
        self.assertEqual(
            {"shipment_id": "ship-order-1-outbound", "status": "RECEIVED"},
            snapshot.logistics,
        )

    def test_route_specs_match_stage3_development_plan(self):
        self.assertEqual(
            [
                ("POST", "/api/v1/orders"),
                ("GET", "/api/v1/orders/{order_id}"),
                ("POST", "/api/v1/orders/{order_id}/cancel"),
                ("POST", "/api/v1/orders/{order_id}/returns"),
                ("POST", "/api/v1/payment-callbacks/mock"),
                ("GET", "/internal/orders/{order_id}/workflow-input"),
                ("POST", "/internal/orders/{order_id}/states"),
                ("POST", "/internal/orders/{order_id}/logistics"),
            ],
            [(route.method, route.path) for route in route_specs()],
        )

    def test_fastapi_app_factory_exposes_stage3_routes_when_dependency_is_available(self):
        try:
            app = create_app()
        except RuntimeError as exc:
            if "FastAPI is required" in str(exc):
                self.skipTest("FastAPI is not installed in this environment")
            raise

        self.assertEqual(
            [
                ("POST", "/api/v1/orders"),
                ("GET", "/api/v1/orders/{order_id}"),
                ("POST", "/api/v1/orders/{order_id}/cancel"),
                ("POST", "/api/v1/orders/{order_id}/returns"),
                ("POST", "/api/v1/payment-callbacks/mock"),
                ("GET", "/internal/orders/{order_id}/workflow-input"),
                ("POST", "/internal/orders/{order_id}/states"),
                ("POST", "/internal/orders/{order_id}/logistics"),
            ],
            [
                (method, route.path)
                for route in app.routes
                for method in sorted(getattr(route, "methods", set()))
                if route.path.startswith(("/api/v1", "/internal"))
            ],
        )


if __name__ == "__main__":
    unittest.main()
