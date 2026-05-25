from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from async_shop_shared.mocks.profile import MockProfile


class InventoryLockStatus(str, Enum):
    LOCKED = "LOCKED"
    CANCELLED = "CANCELLED"
    OUTBOUND = "OUTBOUND"


class InventoryError(RuntimeError):
    pass


class InsufficientStock(InventoryError):
    pass


class InventoryLockNotFound(InventoryError):
    pass


class InvalidInventoryTransition(InventoryError):
    pass


@dataclass(frozen=True)
class StockSnapshot:
    sku: str
    on_hand: int
    available: int
    locked: int


@dataclass
class InventoryLock:
    lock_id: str
    order_id: str
    items: dict[str, int]
    status: InventoryLockStatus = InventoryLockStatus.LOCKED


@dataclass(frozen=True)
class InventoryLockResult:
    lock_id: str
    order_id: str
    items: dict[str, int]


@dataclass(frozen=True)
class InventoryCancelResult:
    lock_id: str
    cancelled: bool


@dataclass(frozen=True)
class InventoryOutboundResult:
    lock_id: str
    outbound: bool


@dataclass(frozen=True)
class InventoryInboundResult:
    order_id: str
    inbound: bool
    items: dict[str, int]


class InventoryStore(Protocol):
    async def seed_stock(self, sku: str, quantity: int) -> None:
        ...

    async def stock_of(self, sku: str) -> StockSnapshot:
        ...

    async def lock_stock(
        self,
        order_id: str,
        items: dict[str, int],
        lock_id: str,
    ) -> InventoryLock:
        ...

    async def cancel_lock(self, lock_id: str) -> InventoryLock:
        ...

    async def outbound(self, lock_id: str) -> InventoryLock:
        ...

    async def inbound(self, order_id: str, items: dict[str, int]) -> None:
        ...

    async def activity_log(self, order_id: str) -> dict[str, list[str]]:
        ...


class InventoryMockService:
    def __init__(self, store: InventoryStore, profile: MockProfile | None = None) -> None:
        self.profile = profile or MockProfile()
        self._store = store

    async def seed(self, sku: str, quantity: int) -> None:
        if quantity < 0:
            raise ValueError("quantity must be non-negative")
        await self._store.seed_stock(sku, quantity)

    async def stock_of(self, sku: str) -> StockSnapshot:
        return await self._store.stock_of(sku)

    async def lock_stock(
        self,
        order_id: str,
        items: dict[str, int],
        idempotency_key: str,
    ) -> InventoryLockResult:
        await self.profile.apply()
        self._validate_items(items)
        lock = await self._store.lock_stock(order_id, dict(items), idempotency_key)
        return InventoryLockResult(lock.lock_id, lock.order_id, dict(lock.items))

    async def cancel_lock(self, lock_id: str) -> InventoryCancelResult:
        await self.profile.apply()
        await self._store.cancel_lock(lock_id)
        return InventoryCancelResult(lock_id, cancelled=True)

    async def outbound(self, lock_id: str) -> InventoryOutboundResult:
        await self.profile.apply()
        await self._store.outbound(lock_id)
        return InventoryOutboundResult(lock_id, outbound=True)

    async def inbound(self, order_id: str, items: dict[str, int]) -> InventoryInboundResult:
        await self.profile.apply()
        self._validate_items(items)
        await self._store.inbound(order_id, dict(items))
        return InventoryInboundResult(order_id=order_id, inbound=True, items=dict(items))

    async def activity_log(self, order_id: str) -> dict[str, list[str]]:
        return await self._store.activity_log(order_id)

    def _validate_items(self, items: dict[str, int]) -> None:
        if not items:
            raise ValueError("items must not be empty")
        for sku, quantity in items.items():
            if not sku:
                raise ValueError("sku must not be empty")
            if quantity <= 0:
                raise ValueError("quantity must be positive")
