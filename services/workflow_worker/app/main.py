from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeVar

from async_shop_shared.config import AppSettings
from services.workflow_worker.app.application import build_worker_plan
from services.workflow_worker.app.application.activities import (
    cancel_inventory_lock,
    create_payment_bill,
    lock_inventory,
    next_logistics_event,
    query_payment_bill,
    record_order_state,
    refund_payment,
    rollback_logistics,
    start_logistics,
    stock_inbound,
    stock_outbound,
)
from services.workflow_worker.app.domain.workflows.order import OrderWorkflow
from services.workflow_worker.app.domain.workflows.return_refund import ReturnRefundWorkflow


ClientT = TypeVar("ClientT")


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
    asyncio.run(_run_worker())


async def connect_temporal_with_retry(
    connect: Callable[..., Awaitable[ClientT]],
    address: str,
    namespace: str,
    *,
    attempts: int = 60,
    delay_seconds: float = 1.0,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> ClientT:
    for attempt in range(1, attempts + 1):
        try:
            return await connect(address, namespace=namespace)
        except Exception:
            if attempt == attempts:
                raise
            print(
                f"temporal is not ready at {address}; retrying connection "
                f"({attempt}/{attempts})",
                flush=True,
            )
            await sleep(delay_seconds)
    raise RuntimeError("temporal connection retry loop exhausted")


def create_health_app(settings: AppSettings | None = None):
    settings = settings or AppSettings.from_mapping()
    try:
        from fastapi import FastAPI
    except ImportError as exc:
        raise RuntimeError("FastAPI is required to run the worker health server") from exc

    app = FastAPI(title="async-shop-worker")

    @app.get("/health/worker")
    async def health() -> dict[str, object]:
        description = describe_worker(settings)
        return {"status": "ok", "task_queue": description["task_queue"]}

    return app


async def _run_worker() -> None:
    try:
        from temporalio.client import Client
        from temporalio.worker import Worker
        import uvicorn
    except ImportError as exc:
        raise RuntimeError("temporalio and uvicorn are required to run the worker service") from exc

    plan = build_worker_plan()
    client = await connect_temporal_with_retry(
        Client.connect,
        plan.temporal_address,
        plan.namespace,
    )
    worker = Worker(
        client,
        task_queue=plan.task_queue,
        workflows=[OrderWorkflow, ReturnRefundWorkflow],
        activities=[
            record_order_state,
            lock_inventory,
            cancel_inventory_lock,
            create_payment_bill,
            query_payment_bill,
            stock_outbound,
            stock_inbound,
            start_logistics,
            next_logistics_event,
            rollback_logistics,
            refund_payment,
        ],
        max_concurrent_activities=sum(
            [
                plan.resource_limits.inventory,
                plan.resource_limits.payment,
                plan.resource_limits.logistics,
            ]
        ),
    )
    health_server = uvicorn.Server(
        uvicorn.Config(create_health_app(), host="0.0.0.0", port=8004, log_level="info")
    )
    print(f"worker ready for {plan.task_queue} at {plan.temporal_address}", flush=True)
    await asyncio.gather(worker.run(), health_server.serve())
