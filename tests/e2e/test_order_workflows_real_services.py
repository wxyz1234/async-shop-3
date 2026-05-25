import os
import time
import unittest
from dataclasses import dataclass
from http.client import HTTPConnection
from json import dumps, loads
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from async_shop_shared.workflows.models import OrderState


REAL_E2E_ENABLED = os.getenv("ASYNC_SHOP_REAL_E2E") == "1"
BASE_URL = os.getenv("ASYNC_SHOP_E2E_BASE_URL", "http://localhost:8000")


@dataclass(frozen=True)
class RealOrderResult:
    order_id: str
    final_state: OrderState
    state_history: list[OrderState]
    activity_log: dict[str, list[str]]
    logistics: dict[str, str] | None


@unittest.skipUnless(
    REAL_E2E_ENABLED,
    "set ASYNC_SHOP_REAL_E2E=1 after starting local Docker services",
)
class RealServiceOrderWorkflowE2ETests(unittest.TestCase):
    def test_feature_scenario_order_completes_normally(self):
        result = self._create_and_wait("sku-normal", OrderState.COMPLETED)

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
        self.assertEqual([result.order_id], result.activity_log["outbound_orders"])
        self.assertEqual([], result.activity_log["refunded_bills"])
        self.assertEqual(
            {"shipment_id": f"ship-{result.order_id}-outbound", "status": "USER_RECEIVED"},
            result.logistics,
        )

    def test_feature_scenario_completed_order_return_refunds(self):
        completed = self._create_and_wait("sku-return", OrderState.COMPLETED)

        response = _post(f"/api/v1/orders/{completed.order_id}/returns", {})
        self.assertEqual(OrderState.RETURN_REQUESTED.value, response["state"])
        result = self._wait_for(completed.order_id, OrderState.REFUND_COMPLETED)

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
            _return_segment(result.state_history),
        )
        self.assertEqual([completed.order_id], result.activity_log["inbound_orders"])
        self.assertEqual(
            [f"bill-{completed.order_id}"],
            result.activity_log["refunded_bills"],
        )
        self.assertEqual(
            {"shipment_id": f"ship-{completed.order_id}-return", "status": "WAREHOUSE_RECEIVED"},
            result.logistics,
        )

    def test_feature_scenario_shipping_cancel_rolls_back_and_refunds(self):
        result = self._create_and_wait("sku-shipping-cancel", OrderState.REFUND_COMPLETED)

        self.assertEqual(OrderState.REFUND_COMPLETED, result.final_state)
        self.assertIn(OrderState.LOGISTICS_ROLLING_BACK, result.state_history)
        self.assertIn(OrderState.STOCK_INBOUND, result.state_history)
        self.assertEqual(
            [f"ship-{result.order_id}-outbound"],
            result.activity_log["rolled_back_shipments"],
        )
        self.assertEqual([result.order_id], result.activity_log["inbound_orders"])
        self.assertEqual([f"bill-{result.order_id}"], result.activity_log["refunded_bills"])
        self.assertEqual(
            {"shipment_id": f"ship-{result.order_id}-outbound", "status": "ROLLED_BACK"},
            result.logistics,
        )

    def test_feature_scenario_payment_failure_releases_inventory(self):
        result = self._create_and_wait("sku-payment-failure", OrderState.PAYMENT_FAILED)

        self.assertEqual(OrderState.PAYMENT_FAILED, result.final_state)
        self.assertEqual(
            [f"lock-{result.order_id}"],
            result.activity_log["cancelled_inventory_locks"],
        )
        self.assertEqual([], result.activity_log["outbound_orders"])
        self.assertEqual([], result.activity_log["started_shipments"])

    def test_feature_scenario_inventory_lock_failure_skips_payment(self):
        result = self._create_and_wait("sku-inventory-failure", OrderState.INVENTORY_LOCK_FAILED)

        self.assertEqual(OrderState.INVENTORY_LOCK_FAILED, result.final_state)
        self.assertEqual(
            [OrderState.CREATED, OrderState.INVENTORY_LOCK_FAILED],
            result.state_history,
        )
        self.assertEqual([], result.activity_log["created_payment_bills"])
        self.assertEqual([], result.activity_log["started_shipments"])

    def test_payment_callback_loss_falls_back_to_bill_query(self):
        result = self._create_and_wait("sku-callback-loss", OrderState.COMPLETED)

        self.assertEqual(OrderState.COMPLETED, result.final_state)
        self.assertIn(OrderState.PAYMENT_PENDING, result.state_history)
        self.assertIn(OrderState.PAID, result.state_history)
        self.assertEqual([], result.activity_log["cancelled_inventory_locks"])

    def _create_and_wait(self, product_id: str, expected_state: OrderState) -> RealOrderResult:
        _require_healthy_service()
        response = _post(
            "/api/v1/orders",
            {
                "user_id": "user-real-e2e",
                "merchant_id": "merchant-real-e2e",
                "items": [
                    {
                        "product_id": product_id,
                        "quantity": 1,
                        "unit_price_cent": 1299,
                        "currency": "CNY",
                    }
                ],
            },
        )
        return self._wait_for(response["order_id"], expected_state)

    def _wait_for(self, order_id: str, expected_state: OrderState) -> RealOrderResult:
        deadline = time.monotonic() + 30
        latest: dict[str, object] | None = None
        while time.monotonic() < deadline:
            latest = _get(f"/api/v1/orders/{order_id}")
            if latest["state"] == expected_state.value:
                return _result_from_response(latest)
            time.sleep(0.5)
        self.fail(f"order {order_id} did not reach {expected_state.value}; latest={latest}")


def _return_segment(states: list[OrderState]) -> list[OrderState]:
    return states[states.index(OrderState.RETURN_REQUESTED) :]


def _result_from_response(response: dict[str, object]) -> RealOrderResult:
    return RealOrderResult(
        order_id=str(response["order_id"]),
        final_state=OrderState(str(response["state"])),
        state_history=[OrderState(state) for state in response["state_history"]],
        activity_log=response["activity_log"],  # type: ignore[arg-type]
        logistics=response["logistics"],  # type: ignore[arg-type]
    )


def _require_healthy_service() -> None:
    try:
        connection = HTTPConnection("localhost", 8000, timeout=1)
        connection.request("GET", "/health")
        response = connection.getresponse()
    except OSError as exc:
        raise unittest.SkipTest("local Docker services are not reachable on localhost:8000") from exc
    finally:
        try:
            connection.close()
        except UnboundLocalError:
            pass
    if response.status != 200:
        raise unittest.SkipTest(f"local Docker services are unhealthy: HTTP {response.status}")


def _get(path: str) -> dict[str, object]:
    return _request("GET", path)


def _post(path: str, payload: dict[str, object]) -> dict[str, object]:
    return _request("POST", path, payload)


def _request(
    method: str,
    path: str,
    payload: dict[str, object] | None = None,
) -> dict[str, object]:
    body = None if payload is None else dumps(payload).encode("utf-8")
    request = Request(
        f"{BASE_URL}{path}",
        data=body,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=5) as response:
            return loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise AssertionError(f"{method} {path} failed with HTTP {exc.code}: {detail}") from exc
    except URLError as exc:
        raise unittest.SkipTest(f"local Docker services are not reachable: {exc}") from exc


if __name__ == "__main__":
    unittest.main()
