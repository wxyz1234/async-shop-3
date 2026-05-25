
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


class InventoryPersistence(Protocol):
    async def record_stock_snapshot(self, snapshot: StockSnapshot) -> None:
        ...

    async def record_inventory_lock(self, lock: InventoryLock) -> None:
        ...


class InventoryMockService:
    def __init__(
        self,
        profile: MockProfile | None = None,
        persistence: InventoryPersistence | None = None,
    ) -> None:
        self.profile = profile or MockProfile()
        self._persistence = persistence
        self._on_hand: dict[str, int] = {}
        self._locked: dict[str, int] = {}
        self._locks: dict[str, InventoryLock] = {}

    def seed(self, sku: str, quantity: int) -> None:
        if quantity < 0:
            raise ValueError("quantity must be non-negative")
        self._on_hand[sku] = quantity
        self._locked.setdefault(sku, 0)

    def stock_of(self, sku: str) -> StockSnapshot:
        on_hand = self._on_hand.get(sku, 0)
        locked = self._locked.get(sku, 0)
        return StockSnapshot(sku=sku, on_hand=on_hand, available=on_hand - locked, locked=locked)

    async def lock_stock(
        self,
        order_id: str,
        items: dict[str, int],
        idempotency_key: str,
    ) -> InventoryLockResult:
        await self.profile.apply()
        self._validate_items(items)
        existing = self._locks.get(idempotency_key)
        if existing is not None:
            return InventoryLockResult(existing.lock_id, existing.order_id, dict(existing.items))

        for sku, quantity in items.items():
            if self.stock_of(sku).available < quantity:
                raise InsufficientStock(f"insufficient stock for {sku}")

        for sku, quantity in items.items():
            self._locked[sku] = self._locked.get(sku, 0) + quantity
        self._locks[idempotency_key] = InventoryLock(
            lock_id=idempotency_key,
            order_id=order_id,
            items=dict(items),
        )
        await self._record_lock(self._locks[idempotency_key])
        await self._record_stock_snapshots(items)
        return InventoryLockResult(idempotency_key, order_id, dict(items))

    async def cancel_lock(self, lock_id: str) -> InventoryCancelResult:
        await self.profile.apply()
        lock = self._require_lock(lock_id)
        if lock.status == InventoryLockStatus.CANCELLED:
            return InventoryCancelResult(lock_id, cancelled=True)
        if lock.status == InventoryLockStatus.OUTBOUND:
            raise InvalidInventoryTransition("cannot cancel an outbound lock")

        for sku, quantity in lock.items.items():
            self._locked[sku] = self._locked.get(sku, 0) - quantity
        lock.status = InventoryLockStatus.CANCELLED
        await self._record_lock(lock)
        await self._record_stock_snapshots(lock.items)
        return InventoryCancelResult(lock_id, cancelled=True)

    async def outbound(self, lock_id: str) -> InventoryOutboundResult:
        await self.profile.apply()
        lock = self._require_lock(lock_id)
        if lock.status == InventoryLockStatus.OUTBOUND:
            return InventoryOutboundResult(lock_id, outbound=True)
        if lock.status != InventoryLockStatus.LOCKED:
            raise InvalidInventoryTransition("only a locked reservation can go outbound")

        for sku, quantity in lock.items.items():
            self._on_hand[sku] = self._on_hand.get(sku, 0) - quantity
            self._locked[sku] = self._locked.get(sku, 0) - quantity
        lock.status = InventoryLockStatus.OUTBOUND
        await self._record_lock(lock)
        await self._record_stock_snapshots(lock.items)
        return InventoryOutboundResult(lock_id, outbound=True)

    async def inbound(self, order_id: str, items: dict[str, int]) -> InventoryInboundResult:
        await self.profile.apply()
        self._validate_items(items)
        for sku, quantity in items.items():
            self._on_hand[sku] = self._on_hand.get(sku, 0) + quantity
            self._locked.setdefault(sku, 0)
        await self._record_stock_snapshots(items)
        return InventoryInboundResult(order_id=order_id, inbound=True, items=dict(items))

    def _require_lock(self, lock_id: str) -> InventoryLock:
        try:
            return self._locks[lock_id]
        except KeyError as exc:
            raise InventoryLockNotFound(lock_id) from exc

    def _validate_items(self, items: dict[str, int]) -> None:
        if not items:
            raise ValueError("items must not be empty")
        for sku, quantity in items.items():
            if not sku:
                raise ValueError("sku must not be empty")
            if quantity <= 0:
                raise ValueError("quantity must be positive")

    async def _record_lock(self, lock: InventoryLock) -> None:
        if self._persistence is None:
            return
        await self._persistence.record_inventory_lock(
            InventoryLock(
                lock_id=lock.lock_id,
                order_id=lock.order_id,
                items=dict(lock.items),
                status=lock.status,
            )
        )

    async def _record_stock_snapshots(self, items: dict[str, int]) -> None:
        if self._persistence is None:
            return
        for sku in items:
            await self._persistence.record_stock_snapshot(self.stock_of(sku))
