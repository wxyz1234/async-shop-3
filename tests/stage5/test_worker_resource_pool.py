import asyncio
import unittest

from services.workflow_worker.app.main import connect_temporal_with_retry, describe_worker
from async_shop_shared.config import AppSettings
from services.workflow_worker.app.infrastructure.resource_pool import (
    ActivityCategory,
    ActivityResourcePool,
    ResourcePoolLimits,
)
from services.workflow_worker.app.application import (
    build_activity_registry,
    build_idempotency_key,
    build_worker_plan,
)


class ResourcePoolTests(unittest.IsolatedAsyncioTestCase):
    async def test_resource_pool_rejects_non_positive_limits(self):
        with self.assertRaises(ValueError):
            ResourcePoolLimits(inventory=0, payment=1, logistics=1)

    async def test_resource_pool_limits_inventory_activity_concurrency(self):
        pool = ActivityResourcePool(
            ResourcePoolLimits(inventory=2, payment=1, logistics=1)
        )
        running = 0
        max_running = 0

        async def inventory_activity():
            nonlocal running, max_running
            async with pool.acquire(ActivityCategory.INVENTORY):
                running += 1
                max_running = max(max_running, running)
                await asyncio.sleep(0.01)
                running -= 1

        await asyncio.gather(*(inventory_activity() for _ in range(5)))

        self.assertEqual(2, max_running)

    async def test_resource_pool_uses_independent_limits_per_activity_category(self):
        pool = ActivityResourcePool(
            ResourcePoolLimits(inventory=1, payment=1, logistics=1)
        )
        entered = []
        release_payment = asyncio.Event()

        async def payment_activity():
            async with pool.acquire(ActivityCategory.PAYMENT):
                entered.append("payment")
                await release_payment.wait()

        async def logistics_activity():
            async with pool.acquire(ActivityCategory.LOGISTICS):
                entered.append("logistics")

        payment_task = asyncio.create_task(payment_activity())
        await asyncio.sleep(0)
        await logistics_activity()
        release_payment.set()
        await payment_task

        self.assertEqual(["payment", "logistics"], entered)


class WorkerPlanTests(unittest.TestCase):
    def test_worker_description_includes_task_queue_pool_and_activity_concurrency(self):
        settings = AppSettings.from_mapping(
            {
                "TEMPORAL_ORDER_TASK_QUEUE": "orders-stage5",
                "WORKER_POOL_SIZE": "3",
                "INVENTORY_ACTIVITY_CONCURRENCY": "2",
                "PAYMENT_ACTIVITY_CONCURRENCY": "4",
                "LOGISTICS_ACTIVITY_CONCURRENCY": "6",
            }
        )

        description = describe_worker(settings)

        self.assertEqual("orders-stage5", description["task_queue"])
        self.assertEqual(3, description["pool_size"])
        self.assertEqual(
            {"inventory": 2, "payment": 4, "logistics": 6},
            description["activity_concurrency"],
        )

    def test_worker_plan_builds_one_consumer_per_worker_pool_slot(self):
        settings = AppSettings.from_mapping(
            {
                "TEMPORAL_ORDER_TASK_QUEUE": "orders-stage5",
                "WORKER_POOL_SIZE": "2",
                "INVENTORY_ACTIVITY_CONCURRENCY": "3",
                "PAYMENT_ACTIVITY_CONCURRENCY": "5",
                "LOGISTICS_ACTIVITY_CONCURRENCY": "7",
            }
        )

        plan = build_worker_plan(settings)

        self.assertEqual("orders-stage5", plan.task_queue)
        self.assertEqual(2, plan.pool_size)
        self.assertEqual(["orders-stage5-0", "orders-stage5-1"], plan.consumer_ids)
        self.assertEqual(
            ResourcePoolLimits(inventory=3, payment=5, logistics=7),
            plan.resource_limits,
        )

    def test_worker_plan_describes_health_check_and_metrics_log_fields(self):
        plan = build_worker_plan(AppSettings.from_mapping())

        self.assertEqual("/health/worker", plan.health_check_path)
        self.assertEqual(
            (
                "task_queue",
                "pool_size",
                "inventory_activity_concurrency",
                "payment_activity_concurrency",
                "logistics_activity_concurrency",
            ),
            plan.metrics_log_fields,
        )

    def test_registry_assigns_categories_retry_timeout_and_idempotency_operations(self):
        registry = build_activity_registry()

        payment_activity = registry["create_payment_bill"]
        inventory_activity = registry["stock_inbound"]
        logistics_activity = registry["rollback_logistics"]

        self.assertEqual(ActivityCategory.PAYMENT, payment_activity.category)
        self.assertEqual("payment.bill.create", payment_activity.idempotency_operation)
        self.assertEqual(3, payment_activity.policy.retry.max_attempts)
        self.assertEqual(30, payment_activity.policy.timeout.start_to_close_seconds)
        self.assertEqual(ActivityCategory.INVENTORY, inventory_activity.category)
        self.assertEqual(ActivityCategory.LOGISTICS, logistics_activity.category)

    def test_idempotency_key_is_stable_across_retries_and_scoped_to_operation(self):
        first_attempt = build_idempotency_key(
            "payment.bill.create", order_id="order-1"
        )
        retry_attempt = build_idempotency_key(
            "payment.bill.create", order_id="order-1"
        )
        refund_key = build_idempotency_key("payment.refund", bill_id="bill-1")

        self.assertEqual(first_attempt, retry_attempt)
        self.assertEqual("payment.bill.create:order_id=order-1", first_attempt)
        self.assertEqual("payment.refund:bill_id=bill-1", refund_key)


class WorkerStartupTests(unittest.IsolatedAsyncioTestCase):
    async def test_temporal_connect_retries_until_server_accepts_connections(self):
        attempts = []
        sleeps = []

        async def connect(address, *, namespace):
            attempts.append((address, namespace))
            if len(attempts) < 3:
                raise RuntimeError("temporal is not ready")
            return "client"

        async def sleep(delay_seconds):
            sleeps.append(delay_seconds)

        client = await connect_temporal_with_retry(
            connect,
            "temporal:7233",
            "default",
            attempts=3,
            delay_seconds=0.25,
            sleep=sleep,
        )

        self.assertEqual("client", client)
        self.assertEqual(
            [
                ("temporal:7233", "default"),
                ("temporal:7233", "default"),
                ("temporal:7233", "default"),
            ],
            attempts,
        )
        self.assertEqual([0.25, 0.25], sleeps)


if __name__ == "__main__":
    unittest.main()
