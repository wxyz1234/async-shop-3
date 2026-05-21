import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass
from enum import Enum
from typing import AsyncIterator


class ActivityCategory(str, Enum):
    INVENTORY = "inventory"
    PAYMENT = "payment"
    LOGISTICS = "logistics"


@dataclass(frozen=True)
class ResourcePoolLimits:
    inventory: int
    payment: int
    logistics: int

    def __post_init__(self) -> None:
        for name, value in (
            ("inventory", self.inventory),
            ("payment", self.payment),
            ("logistics", self.logistics),
        ):
            if value < 1:
                raise ValueError(f"{name} concurrency must be at least 1")

    def limit_for(self, category: ActivityCategory) -> int:
        if category == ActivityCategory.INVENTORY:
            return self.inventory
        if category == ActivityCategory.PAYMENT:
            return self.payment
        if category == ActivityCategory.LOGISTICS:
            return self.logistics
        raise ValueError(f"Unsupported activity category: {category}")


class ActivityResourcePool:
    def __init__(self, limits: ResourcePoolLimits):
        self._limits = limits
        self._semaphores = {
            category: asyncio.Semaphore(limits.limit_for(category))
            for category in ActivityCategory
        }

    @property
    def limits(self) -> ResourcePoolLimits:
        return self._limits

    @asynccontextmanager
    async def acquire(self, category: ActivityCategory) -> AsyncIterator[None]:
        semaphore = self._semaphores[category]
        await semaphore.acquire()
        try:
            yield
        finally:
            semaphore.release()
