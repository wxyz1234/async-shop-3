
from dataclasses import dataclass, replace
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


class PaymentPersistence(Protocol):
    async def record_payment_bill(self, bill: PaymentBill) -> None:
        ...

    async def record_payment_refund(self, refund: RefundResult) -> None:
        ...

    async def record_payment_callback(self, callback: CallbackPlan) -> None:
        ...


class PaymentMockService:
    def __init__(
        self,
        profile: MockProfile | None = None,
        persistence: PaymentPersistence | None = None,
    ) -> None:
        self.profile = profile or MockProfile()
        self._persistence = persistence
        self._bills: dict[str, PaymentBill] = {}
        self._refunds: dict[str, RefundResult] = {}

    async def create_bill(
        self,
        order_id: str,
        amount_cents: int,
        idempotency_key: str,
    ) -> PaymentBill:
        await self.profile.apply()
        if amount_cents <= 0:
            raise ValueError("amount_cents must be positive")
        bill = self._bills.get(idempotency_key)
        if bill is None:
            bill = PaymentBill(
                bill_id=idempotency_key,
                order_id=order_id,
                amount_cents=amount_cents,
            )
            self._bills[idempotency_key] = bill
            await self._record_bill(bill)
        return bill

    async def query_bill(self, bill_id: str) -> PaymentBill:
        await self.profile.apply()
        return self._require_bill(bill_id)

    async def cancel_bill(self, bill_id: str) -> PaymentBill:
        await self.profile.apply()
        bill = self._require_bill(bill_id)
        if bill.status == PaymentStatus.CANCELLED:
            return bill
        if bill.status != PaymentStatus.PENDING:
            raise InvalidPaymentTransition("only pending bills can be cancelled")
        bill.status = PaymentStatus.CANCELLED
        await self._record_bill(bill)
        return bill

    async def mark_paid(self, bill_id: str) -> PaymentBill:
        await self.profile.apply()
        bill = self._require_bill(bill_id)
        if bill.status != PaymentStatus.PENDING:
            raise InvalidPaymentTransition("only pending bills can be paid")
        bill.status = PaymentStatus.SUCCEEDED
        await self._record_bill(bill)
        return bill

    async def mark_failed(self, bill_id: str) -> PaymentBill:
        await self.profile.apply()
        bill = self._require_bill(bill_id)
        if bill.status != PaymentStatus.PENDING:
            raise InvalidPaymentTransition("only pending bills can fail")
        bill.status = PaymentStatus.FAILED
        await self._record_bill(bill)
        return bill

    async def refund_bill(self, bill_id: str, idempotency_key: str) -> RefundResult:
        await self.profile.apply()
        existing = self._refunds.get(idempotency_key)
        if existing is not None:
            return existing

        bill = self._require_bill(bill_id)
        if bill.status == PaymentStatus.REFUNDED:
            result = RefundResult(idempotency_key, bill_id, PaymentStatus.REFUNDED)
            self._refunds[idempotency_key] = result
            await self._record_refund(result)
            return result
        if bill.status != PaymentStatus.SUCCEEDED:
            raise InvalidPaymentTransition("only succeeded bills can be refunded")
        bill.status = PaymentStatus.REFUNDED
        result = RefundResult(idempotency_key, bill_id, PaymentStatus.REFUNDED)
        self._refunds[idempotency_key] = result
        await self._record_bill(bill)
        await self._record_refund(result)
        return result

    async def plan_callback(self, bill_id: str, status: PaymentStatus) -> CallbackPlan:
        await self.profile.apply()
        self._require_bill(bill_id)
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
        await self._record_callback(plan)
        return plan

    def _require_bill(self, bill_id: str) -> PaymentBill:
        try:
            return self._bills[bill_id]
        except KeyError as exc:
            raise PaymentBillNotFound(bill_id) from exc

    async def _record_bill(self, bill: PaymentBill) -> None:
        if self._persistence is None:
            return
        await self._persistence.record_payment_bill(replace(bill))

    async def _record_refund(self, refund: RefundResult) -> None:
        if self._persistence is None:
            return
        await self._persistence.record_payment_refund(refund)

    async def _record_callback(self, callback: CallbackPlan) -> None:
        if self._persistence is None:
            return
        await self._persistence.record_payment_callback(callback)
