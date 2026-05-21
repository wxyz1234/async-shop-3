import asyncio
import random
from dataclasses import dataclass, field


class MockProfileError(RuntimeError):
    """Base class for failures injected by a mock profile."""


class MockFailureError(MockProfileError):
    """Infrastructure-style failure, suitable for mapping to a 5xx response."""


class MockTimeoutError(MockProfileError):
    """Timeout injected by the mock profile."""


class BusinessFailureError(MockProfileError):
    """Business-level failure, suitable for mapping to a successful error payload."""


@dataclass
class MockProfile:
    average_delay_ms: int = 0
    random_delay_ms: int = 0
    failure_rate: float = 0.0
    timeout_rate: float = 0.0
    business_failure_rate: float = 0.0
    payment_callback_drop_rate: float = 0.0
    payment_callback_duplicate_rate: float = 0.0
    rng: random.Random = field(default_factory=random.Random, repr=False)

    def __post_init__(self) -> None:
        if self.average_delay_ms < 0:
            raise ValueError("average_delay_ms must be non-negative")
        if self.random_delay_ms < 0:
            raise ValueError("random_delay_ms must be non-negative")
        for field_name in [
            "failure_rate",
            "timeout_rate",
            "business_failure_rate",
            "payment_callback_drop_rate",
            "payment_callback_duplicate_rate",
        ]:
            value = getattr(self, field_name)
            if value < 0.0 or value > 1.0:
                raise ValueError(f"{field_name} must be between 0.0 and 1.0")

    async def apply(self) -> None:
        delay_ms = self.delay_ms()
        if delay_ms:
            await asyncio.sleep(delay_ms / 1000)
        if self._hit(self.timeout_rate):
            raise MockTimeoutError("mock operation timed out")
        if self._hit(self.failure_rate):
            raise MockFailureError("mock operation failed")
        if self._hit(self.business_failure_rate):
            raise BusinessFailureError("mock operation returned business failure")

    def delay_ms(self) -> int:
        random_delay = self.rng.uniform(0, self.random_delay_ms) if self.random_delay_ms else 0
        return int(self.average_delay_ms + random_delay)

    def callback_dropped(self) -> bool:
        return self._hit(self.payment_callback_drop_rate)

    def callback_delivery_count(self) -> int:
        return 2 if self._hit(self.payment_callback_duplicate_rate) else 1

    def _hit(self, rate: float) -> bool:
        return rate >= 1.0 or (rate > 0.0 and self.rng.random() < rate)

