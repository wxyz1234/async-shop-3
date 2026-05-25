from dataclasses import dataclass

from async_shop_shared.domain.orders.models import Money


@dataclass(frozen=True)
class Merchant:
    merchant_id: str
    name: str


@dataclass(frozen=True)
class Store:
    store_id: str
    merchant_id: str
    name: str


@dataclass(frozen=True)
class Product:
    product_id: str
    merchant_id: str
    store_id: str
    name: str
    price: Money
