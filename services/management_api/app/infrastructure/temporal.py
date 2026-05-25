from __future__ import annotations

from typing import Any, Protocol

from async_shop_shared.config import TemporalSettings
from async_shop_shared.workflows.models import OrderCommand, ReturnCommand
from async_shop_shared.workflows.models import PaymentStatus


class TemporalClient(Protocol):
    async def start_order_workflow(self, order_id: str) -> str:
        ...

    async def start_return_workflow(self, order_id: str, bill_id: str) -> str:
        ...

    async def signal_order_workflow(
        self,
        workflow_id: str,
        signal_name: str,
        payload: Any | None = None,
    ) -> None:
        ...


class FakeTemporalClient:
    def __init__(self) -> None:
        self.started_order_workflows: list[tuple[str, str]] = []
        self.started_return_workflows: list[tuple[str, str, str]] = []
        self.signals: list[tuple[str, str, Any | None]] = []

    async def start_order_workflow(self, order_id: str) -> str:
        workflow_id = f"orders/{order_id}"
        self.started_order_workflows.append((workflow_id, order_id))
        return workflow_id

    async def start_return_workflow(self, order_id: str, bill_id: str) -> str:
        workflow_id = f"returns/{order_id}"
        self.started_return_workflows.append((workflow_id, order_id, bill_id))
        return workflow_id

    async def signal_order_workflow(
        self,
        workflow_id: str,
        signal_name: str,
        payload: PaymentStatus | None = None,
    ) -> None:
        self.signals.append((workflow_id, signal_name, payload))


class RealTemporalClient:
    def __init__(self, settings: TemporalSettings) -> None:
        self._settings = settings

    async def start_order_workflow(self, order_id: str) -> str:
        from temporalio.client import Client

        from services.workflow_worker.app.domain.workflows.order import OrderWorkflow

        workflow_id = f"orders/{order_id}"
        client = await Client.connect(
            self._settings.address,
            namespace=self._settings.namespace,
        )
        await client.start_workflow(
            OrderWorkflow.run,
            OrderCommand(order_id=order_id),
            id=workflow_id,
            task_queue=self._settings.order_task_queue,
        )
        return workflow_id

    async def start_return_workflow(self, order_id: str, bill_id: str) -> str:
        from temporalio.client import Client

        from services.workflow_worker.app.domain.workflows.return_refund import ReturnRefundWorkflow

        workflow_id = f"returns/{order_id}"
        client = await Client.connect(
            self._settings.address,
            namespace=self._settings.namespace,
        )
        await client.start_workflow(
            ReturnRefundWorkflow.run,
            ReturnCommand(order_id=order_id, bill_id=bill_id),
            id=workflow_id,
            task_queue=self._settings.order_task_queue,
        )
        return workflow_id

    async def signal_order_workflow(
        self,
        workflow_id: str,
        signal_name: str,
        payload: Any | None = None,
    ) -> None:
        from temporalio.client import Client

        client = await Client.connect(
            self._settings.address,
            namespace=self._settings.namespace,
        )
        handle = client.get_workflow_handle(workflow_id)
        if payload is None:
            await handle.signal(signal_name)
        else:
            await handle.signal(signal_name, payload)
