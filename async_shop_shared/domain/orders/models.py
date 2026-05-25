from dataclasses import dataclass
from functools import reduce
from typing import Sequence

from async_shop_shared.workflows.models import OrderState


@dataclass(frozen=True)
class Money:
    amount_cent: int
    currency: str

    @classmethod
    def cny_cent(cls, amount_cent: int) -> "Money":
        return cls(amount_cent=amount_cent, currency="CNY")

    def __add__(self, other: "Money") -> "Money":
        if self.currency != other.currency:
            raise ValueError("cannot add money with different currencies")
        return Money(amount_cent=self.amount_cent + other.amount_cent, currency=self.currency)

    def multiply(self, quantity: int) -> "Money":
        if quantity <= 0:
            raise ValueError("quantity must be positive")
        return Money(amount_cent=self.amount_cent * quantity, currency=self.currency)


@dataclass(frozen=True)
class OrderItem:
    product_id: str
    quantity: int
    unit_price: Money

    @property
    def line_total(self) -> Money:
        return self.unit_price.multiply(self.quantity)


@dataclass(frozen=True)
class Order:
    order_id: str
    user_id: str
    merchant_id: str
    items: Sequence[OrderItem]
    total_amount: Money
    state: OrderState

    @classmethod
    def create(
        cls,
        order_id: str,
        user_id: str,
        merchant_id: str,
        items: Sequence[OrderItem],
    ) -> "Order":
        if not items:
            raise ValueError("order must contain at least one item")
        total = reduce(lambda left, right: left + right.line_total, items[1:], items[0].line_total)
        return cls(
            order_id=order_id,
            user_id=user_id,
            merchant_id=merchant_id,
            items=tuple(items),
            total_amount=total,
            state=OrderState.CREATED,
        )
