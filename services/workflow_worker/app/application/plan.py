from __future__ import annotations

from dataclasses import dataclass

from async_shop_shared.config import AppSettings
from services.workflow_worker.app.infrastructure.resource_pool import ResourcePoolLimits


@dataclass(frozen=True)
class WorkerPlan:
    temporal_address: str
    namespace: str
    task_queue: str
    pool_size: int
    consumer_ids: list[str]
    resource_limits: ResourcePoolLimits
    health_check_path: str
    metrics_log_fields: tuple[str, ...]


def build_worker_plan(settings: AppSettings | None = None) -> WorkerPlan:
    settings = settings or AppSettings.from_mapping()
    pool_size = settings.worker.pool_size
    task_queue = settings.temporal.order_task_queue
    return WorkerPlan(
        temporal_address=settings.temporal.address,
        namespace=settings.temporal.namespace,
        task_queue=task_queue,
        pool_size=pool_size,
        consumer_ids=[f"{task_queue}-{index}" for index in range(pool_size)],
        resource_limits=ResourcePoolLimits(
            inventory=settings.worker.inventory_activity_concurrency,
            payment=settings.worker.payment_activity_concurrency,
            logistics=settings.worker.logistics_activity_concurrency,
        ),
        health_check_path="/health/worker",
        metrics_log_fields=(
            "task_queue",
            "pool_size",
            "inventory_activity_concurrency",
            "payment_activity_concurrency",
            "logistics_activity_concurrency",
        ),
    )
