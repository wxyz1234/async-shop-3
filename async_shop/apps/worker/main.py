from async_shop.config import AppSettings


def describe_worker(settings: AppSettings | None = None) -> dict[str, object]:
    settings = settings or AppSettings.from_mapping()
    return {
        "temporal_address": settings.temporal.address,
        "namespace": settings.temporal.namespace,
        "task_queue": settings.temporal.order_task_queue,
        "pool_size": settings.worker.pool_size,
    }


def main() -> None:
    description = describe_worker()
    print(f"worker-pool ready for {description['task_queue']} at {description['temporal_address']}")
