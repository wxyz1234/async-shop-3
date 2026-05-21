from __future__ import annotations

from typing import Any, Protocol

from async_shop.workflows.models import PaymentStatus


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

