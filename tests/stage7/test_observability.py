import json
import pathlib
import unittest

from async_shop_shared.observability import (
    MetricsSnapshot,
    build_health_payload,
    build_structured_log_event,
)


PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]


class ObservabilityTests(unittest.TestCase):
    def test_structured_log_event_keeps_order_workflow_activity_and_state_context(self):
        event = build_structured_log_event(
            event="order.state.changed",
            order_id="order-1001",
            workflow_id="OrderWorkflow/order-1001",
            run_id="run-abc",
            activity="record_order_state",
            state="PAID",
            message="订单状态已持久化",
        )

        self.assertEqual("order.state.changed", event["event"])
        self.assertEqual("order-1001", event["order_id"])
        self.assertEqual("OrderWorkflow/order-1001", event["workflow_id"])
        self.assertEqual("run-abc", event["run_id"])
        self.assertEqual("record_order_state", event["activity"])
        self.assertEqual("PAID", event["state"])
        self.assertEqual("订单状态已持久化", event["message"])
        self.assertEqual("INFO", event["level"])

        json.dumps(event, ensure_ascii=False)

    def test_health_payload_summarises_service_dependencies_and_metrics(self):
        metrics = MetricsSnapshot(
            orders_started=12,
            orders_completed=9,
            orders_failed=1,
            activities_started=30,
            activities_failed=2,
            open_workflows=3,
            queued_activities=4,
        )

        payload = build_health_payload(
            service="management-api",
            environment="local",
            checks={"postgres": True, "temporal": False},
            metrics=metrics,
        )

        self.assertEqual("degraded", payload["status"])
        self.assertEqual("management-api", payload["service"])
        self.assertEqual("local", payload["environment"])
        self.assertEqual({"postgres": "ok", "temporal": "failed"}, payload["checks"])
        self.assertEqual(metrics.to_dict(), payload["metrics"])

    def test_metrics_snapshot_exposes_failure_rate_and_plain_dict(self):
        snapshot = MetricsSnapshot(
            orders_started=5,
            orders_completed=3,
            orders_failed=2,
            activities_started=10,
            activities_failed=1,
            open_workflows=1,
            queued_activities=0,
        )

        self.assertEqual(0.4, snapshot.order_failure_rate)
        self.assertEqual(0.1, snapshot.activity_failure_rate)
        self.assertEqual(
            {
                "orders_started": 5,
                "orders_completed": 3,
                "orders_failed": 2,
                "order_failure_rate": 0.4,
                "activities_started": 10,
                "activities_failed": 1,
                "activity_failure_rate": 0.1,
                "open_workflows": 1,
                "queued_activities": 0,
            },
            snapshot.to_dict(),
        )

    def test_operations_documents_cover_local_run_fault_injection_temporal_and_replay(self):
        operations = (PROJECT_ROOT / "docs" / "operations.md").read_text(encoding="utf-8")
        observability = (PROJECT_ROOT / "docs" / "observability.md").read_text(
            encoding="utf-8"
        )

        for required_topic in ["本地启动", "故障注入", "Temporal 调试", "失败订单重放"]:
            self.assertIn(required_topic, operations)

        for required_topic in ["结构化日志", "健康检查", "基础指标", "order_id"]:
            self.assertIn(required_topic, observability)


if __name__ == "__main__":
    unittest.main()
