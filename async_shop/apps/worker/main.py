from async_shop.config import AppSettings
from async_shop.worker import build_worker_plan


def describe_worker(settings: AppSettings | None = None) -> dict[str, object]:
    plan = build_worker_plan(settings)
    return {
        "temporal_address": plan.temporal_address,
        "namespace": plan.namespace,
        "task_queue": plan.task_queue,
        "pool_size": plan.pool_size,
        "consumers": plan.consumer_ids,
        "activity_concurrency": {
            "inventory": plan.resource_limits.inventory,
            "payment": plan.resource_limits.payment,
            "logistics": plan.resource_limits.logistics,
        },
        "health_check_path": plan.health_check_path,
        "metrics_log_fields": plan.metrics_log_fields,
    }


def main() -> None:
    description = describe_worker()
    print(f"worker-pool ready for {description['task_queue']} at {description['temporal_address']}")
