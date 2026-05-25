from typing import Protocol

from async_shop_shared.workflows.models import InventoryLockResult, LogisticsDirection, PaymentBillResult


class InventoryPort(Protocol):
    async def lock_inventory(self, order_id: str) -> InventoryLockResult:
        ...

    async def cancel_inventory_lock(self, lock_id: str) -> None:
        ...

    async def stock_outbound(self, order_id: str) -> None:
        ...

    async def stock_inbound(self, order_id: str) -> None:
        ...


class PaymentPort(Protocol):
    async def create_payment_bill(self, order_id: str) -> PaymentBillResult:
        ...

    async def refund_payment(self, bill_id: str) -> None:
        ...


class LogisticsPort(Protocol):
    async def start_logistics(self, order_id: str, direction: LogisticsDirection) -> str:
        ...
