from dataclasses import dataclass, field
from typing import Mapping


@dataclass(frozen=True)
class ActivityRetryPolicy:
    max_attempts: int = 3
    initial_interval_seconds: int = 1
    backoff_coefficient: float = 2.0
    maximum_interval_seconds: int = 10
    non_retryable_error_types: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class ActivityTimeoutPolicy:
    start_to_close_seconds: int = 30
    schedule_to_close_seconds: int = 120


@dataclass(frozen=True)
class ActivityExecutionPolicy:
    retry: ActivityRetryPolicy = field(default_factory=ActivityRetryPolicy)
    timeout: ActivityTimeoutPolicy = field(default_factory=ActivityTimeoutPolicy)


def build_idempotency_key(operation: str, **business_keys: str) -> str:
    if not operation:
        raise ValueError("operation is required")
    if not business_keys:
        raise ValueError("at least one business key is required")
    return f"{operation}:{_format_business_keys(business_keys)}"


def _format_business_keys(business_keys: Mapping[str, str]) -> str:
    parts = []
    for key in sorted(business_keys):
        value = business_keys[key]
        if value is None or value == "":
            raise ValueError(f"{key} is required")
        parts.append(f"{key}={value}")
    return ":".join(parts)
