from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from async_shop_shared.mocks.profile import MockProfile


class PaymentStatus(str, Enum):
    PENDING = "PENDING"
    SUCCEEDED = "SUCCEEDED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"
    REFUNDED = "REFUNDED"


class PaymentError(RuntimeError):
    pass


class PaymentBillNotFound(PaymentError):
    pass


class InvalidPaymentTransition(PaymentError):
    pass


@dataclass
class PaymentBill:
    bill_id: str
    order_id: str
    amount_cents: int
    status: PaymentStatus = PaymentStatus.PENDING


@dataclass(frozen=True)
class RefundResult:
    refund_id: str
    bill_id: str
    status: PaymentStatus


@dataclass(frozen=True)
class CallbackPlan:
    bill_id: str
    event_id: str
    status: PaymentStatus
    delay_ms: int
    delivery_count: int
    dropped: bool


class PaymentStore(Protocol):
    async def create_bill(
        self,
        order_id: str,
        amount_cents: int,
        bill_id: str,
        scenario: str,
    ) -> PaymentBill:
        ...

    async def get_bill(self, bill_id: str) -> PaymentBill | None:
        ...

    async def get_bill_for_order(self, order_id: str) -> PaymentBill | None:
        ...

    async def set_bill_status(self, bill_id: str, status: PaymentStatus) -> PaymentBill:
        ...

    async def bill_scenario(self, bill_id: str) -> str:
        ...

    async def record_bill_query(self, bill_id: str) -> int:
        ...

    async def create_refund(self, refund_id: str, bill_id: str) -> RefundResult:
        ...

    async def record_callback(self, callback: CallbackPlan) -> None:
        ...

    async def activity_log(self, order_id: str) -> dict[str, list[str]]:
        ...


class PaymentMockService:
    def __init__(self, store: PaymentStore, profile: MockProfile | None = None) -> None:
        self.profile = profile or MockProfile()
        self._store = store

    async def create_bill(
        self,
        order_id: str,
        amount_cents: int,
        idempotency_key: str,
        scenario: str = "normal",
    ) -> PaymentBill:
        await self.profile.apply()
        if amount_cents <= 0:
            raise ValueError("amount_cents must be positive")
        return await self._store.create_bill(order_id, amount_cents, idempotency_key, scenario)

    async def query_bill(self, bill_id: str) -> PaymentBill:
        await self.profile.apply()
        bill = await self._require_bill(bill_id)
        scenario = await self._store.bill_scenario(bill_id)
        if scenario == "callback_loss" and bill.status == PaymentStatus.PENDING:
            previous_count = await self._store.record_bill_query(bill_id)
            if previous_count == 0:
                await self._store.set_bill_status(bill_id, PaymentStatus.SUCCEEDED)
                return bill
            bill = await self._require_bill(bill_id)
        return bill

    async def bill_for_order(self, order_id: str) -> PaymentBill | None:
        await self.profile.apply()
        return await self._store.get_bill_for_order(order_id)

    async def cancel_bill(self, bill_id: str) -> PaymentBill:
        await self.profile.apply()
        bill = await self._require_bill(bill_id)
        if bill.status == PaymentStatus.CANCELLED:
            return bill
        if bill.status != PaymentStatus.PENDING:
            raise InvalidPaymentTransition("only pending bills can be cancelled")
        return await self._store.set_bill_status(bill_id, PaymentStatus.CANCELLED)

    async def mark_paid(self, bill_id: str) -> PaymentBill:
        await self.profile.apply()
        bill = await self._require_bill(bill_id)
        if bill.status != PaymentStatus.PENDING:
            raise InvalidPaymentTransition("only pending bills can be paid")
        return await self._store.set_bill_status(bill_id, PaymentStatus.SUCCEEDED)

    async def mark_failed(self, bill_id: str) -> PaymentBill:
        await self.profile.apply()
        bill = await self._require_bill(bill_id)
        if bill.status != PaymentStatus.PENDING:
            raise InvalidPaymentTransition("only pending bills can fail")
        return await self._store.set_bill_status(bill_id, PaymentStatus.FAILED)

    async def refund_bill(self, bill_id: str, idempotency_key: str) -> RefundResult:
        await self.profile.apply()
        bill = await self._require_bill(bill_id)
        if bill.status == PaymentStatus.REFUNDED:
            return await self._store.create_refund(idempotency_key, bill_id)
        if bill.status != PaymentStatus.SUCCEEDED:
            raise InvalidPaymentTransition("only succeeded bills can be refunded")
        await self._store.set_bill_status(bill_id, PaymentStatus.REFUNDED)
        return await self._store.create_refund(idempotency_key, bill_id)

    async def plan_callback(self, bill_id: str, status: PaymentStatus) -> CallbackPlan:
        await self.profile.apply()
        await self._require_bill(bill_id)
        dropped = self.profile.callback_dropped()
        delivery_count = 0 if dropped else self.profile.callback_delivery_count()
        plan = CallbackPlan(
            bill_id=bill_id,
            event_id=f"callback-{bill_id}-{status.value.lower()}",
            status=status,
            delay_ms=self.profile.delay_ms(),
            delivery_count=delivery_count,
            dropped=dropped,
        )
        await self._store.record_callback(plan)
        return plan

    async def activity_log(self, order_id: str) -> dict[str, list[str]]:
        return await self._store.activity_log(order_id)

    async def _require_bill(self, bill_id: str) -> PaymentBill:
        bill = await self._store.get_bill(bill_id)
        if bill is None:
            raise PaymentBillNotFound(bill_id)
        return bill
