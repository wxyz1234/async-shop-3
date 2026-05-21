from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from async_shop.workflows.models import OrderState, PaymentStatus


@dataclass
class OrderSnapshot:
    order_id: str
    user_id: str
    merchant_id: str
    items: list[dict[str, Any]]
    total_amount_cent: int
    currency: str
    workflow_id: str
    state: OrderState = OrderState.CREATED
    state_history: list[OrderState] = field(default_factory=lambda: [OrderState.CREATED])
    failure_reason: str | None = None
    payment: dict[str, Any] | None = None
    logistics: dict[str, str] | None = None


class InMemoryOrderRepository:
    def __init__(self) -> None:
        self._orders: dict[str, OrderSnapshot] = {}
        self._next_order_number = 1

    def next_order_id(self) -> str:
        order_id = f"order-{self._next_order_number:06d}"
        self._next_order_number += 1
        return order_id

    async def save_created_order(
        self,
        *,
        order_id: str,
        user_id: str,
        merchant_id: str,
        items: list[dict[str, Any]],
        total_amount_cent: int,
        currency: str,
        workflow_id: str,
    ) -> OrderSnapshot:
        snapshot = OrderSnapshot(
            order_id=order_id,
            user_id=user_id,
            merchant_id=merchant_id,
            items=items,
            total_amount_cent=total_amount_cent,
            currency=currency,
            workflow_id=workflow_id,
        )
        self._orders[order_id] = snapshot
        return snapshot

    async def get_order(self, order_id: str) -> OrderSnapshot:
        try:
            return self._orders[order_id]
        except KeyError as exc:
            raise KeyError(f"order not found: {order_id}") from exc

    async def record_state(self, order_id: str, state: OrderState) -> None:
        snapshot = await self.get_order(order_id)
        snapshot.state = state
        snapshot.state_history.append(state)

    async def record_failure(self, order_id: str, reason: str) -> None:
        snapshot = await self.get_order(order_id)
        snapshot.failure_reason = reason

    async def record_payment(self, order_id: str, *, bill_id: str, status: PaymentStatus) -> None:
        snapshot = await self.get_order(order_id)
        snapshot.payment = {"bill_id": bill_id, "status": status}

    async def record_logistics(self, order_id: str, *, shipment_id: str, status: str) -> None:
        snapshot = await self.get_order(order_id)
        snapshot.logistics = {"shipment_id": shipment_id, "status": status}

