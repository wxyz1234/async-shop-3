from __future__ import annotations

from typing import Any

from async_shop.apps.management_api.repository import InMemoryOrderRepository, OrderSnapshot
from async_shop.apps.management_api.temporal import TemporalClient
from async_shop.workflows.models import OrderState, PaymentStatus


class ManagementApi:
    def __init__(self, repository: InMemoryOrderRepository, temporal: TemporalClient) -> None:
        self.repository = repository
        self.temporal = temporal

    async def create_order(self, payload: dict[str, Any]) -> dict[str, Any]:
        items = self._validated_items(payload.get("items"))
        currency = items[0]["currency"]
        total_amount_cent = sum(item["quantity"] * item["unit_price_cent"] for item in items)
        order_id = self.repository.next_order_id()
        workflow_id = await self.temporal.start_order_workflow(order_id)
        snapshot = await self.repository.save_created_order(
            order_id=order_id,
            user_id=self._required_text(payload, "user_id"),
            merchant_id=self._required_text(payload, "merchant_id"),
            items=items,
            total_amount_cent=total_amount_cent,
            currency=currency,
            workflow_id=workflow_id,
        )
        return self._order_created_response(snapshot)

    async def get_order(self, order_id: str) -> dict[str, Any]:
        snapshot = await self.repository.get_order(order_id)
        return self._order_detail_response(snapshot)

    async def cancel_order(self, order_id: str) -> dict[str, str]:
        snapshot = await self.repository.get_order(order_id)
        await self.temporal.signal_order_workflow(snapshot.workflow_id, "cancel_requested")
        await self.repository.record_state(order_id, OrderState.CANCEL_REQUESTED)
        return {"order_id": order_id, "state": OrderState.CANCEL_REQUESTED.value}

    async def create_return(self, order_id: str) -> dict[str, str]:
        snapshot = await self.repository.get_order(order_id)
        if snapshot.state != OrderState.COMPLETED:
            raise ValueError("return can only be created for a completed order")
        if snapshot.payment is None or not snapshot.payment.get("bill_id"):
            raise ValueError("return requires a payment bill")

        bill_id = str(snapshot.payment["bill_id"])
        workflow_id = await self.temporal.start_return_workflow(order_id, bill_id)
        await self.repository.record_state(order_id, OrderState.RETURN_REQUESTED)
        return {
            "order_id": order_id,
            "workflow_id": workflow_id,
            "state": OrderState.RETURN_REQUESTED.value,
        }

    async def receive_payment_callback(self, payload: dict[str, Any]) -> dict[str, Any]:
        order_id = self._required_text(payload, "order_id")
        bill_id = self._required_text(payload, "bill_id")
        status = PaymentStatus(self._required_text(payload, "status"))
        snapshot = await self.repository.get_order(order_id)

        await self.repository.record_payment(order_id, bill_id=bill_id, status=status)
        await self.temporal.signal_order_workflow(
            snapshot.workflow_id,
            "payment_callback_received",
            status,
        )
        return {"order_id": order_id, "accepted": True}

    def _validated_items(self, raw_items: Any) -> list[dict[str, Any]]:
        if not isinstance(raw_items, list) or not raw_items:
            raise ValueError("order must contain at least one item")

        items: list[dict[str, Any]] = []
        for raw_item in raw_items:
            if not isinstance(raw_item, dict):
                raise ValueError("order item must be an object")
            quantity = int(raw_item.get("quantity", 0))
            unit_price_cent = int(raw_item.get("unit_price_cent", 0))
            if quantity <= 0:
                raise ValueError("quantity must be positive")
            if unit_price_cent < 0:
                raise ValueError("unit_price_cent must be non-negative")
            currency = str(raw_item.get("currency") or "CNY")
            if items and items[0]["currency"] != currency:
                raise ValueError("all order items must use the same currency")
            items.append(
                {
                    "product_id": self._required_text(raw_item, "product_id"),
                    "quantity": quantity,
                    "unit_price_cent": unit_price_cent,
                    "currency": currency,
                }
            )
        return items

    def _required_text(self, payload: dict[str, Any], key: str) -> str:
        value = payload.get(key)
        if not isinstance(value, str) or not value:
            raise ValueError(f"{key} is required")
        return value

    def _order_created_response(self, snapshot: OrderSnapshot) -> dict[str, Any]:
        return {
            "order_id": snapshot.order_id,
            "workflow_id": snapshot.workflow_id,
            "state": snapshot.state.value,
            "total_amount_cent": snapshot.total_amount_cent,
            "currency": snapshot.currency,
        }

    def _order_detail_response(self, snapshot: OrderSnapshot) -> dict[str, Any]:
        payment = None
        if snapshot.payment is not None:
            payment = {
                "bill_id": snapshot.payment["bill_id"],
                "status": snapshot.payment["status"].value,
            }
        return {
            "order_id": snapshot.order_id,
            "workflow_id": snapshot.workflow_id,
            "state": snapshot.state.value,
            "state_history": [state.value for state in snapshot.state_history],
            "failure_reason": snapshot.failure_reason,
            "payment": payment,
            "logistics": snapshot.logistics,
            "items": snapshot.items,
            "total_amount_cent": snapshot.total_amount_cent,
            "currency": snapshot.currency,
        }
