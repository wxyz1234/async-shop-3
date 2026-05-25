import os
from dataclasses import dataclass
from typing import Mapping, Optional


@dataclass(frozen=True)
class PostgresSettings:
    host: str = "postgres"
    port: int = 5432
    database: str = "async_shop"
    user: str = "async_shop"
    password: str = "async_shop"


@dataclass(frozen=True)
class TemporalSettings:
    address: str = "temporal:7233"
    namespace: str = "default"
    order_task_queue: str = "orders"


@dataclass(frozen=True)
class WorkerSettings:
    pool_size: int = 4
    inventory_activity_concurrency: int = 8
    payment_activity_concurrency: int = 8
    logistics_activity_concurrency: int = 8


@dataclass(frozen=True)
class MockSettings:
    average_delay_ms: int = 100
    random_delay_ms: int = 250
    failure_rate: float = 0.0
    timeout_rate: float = 0.0
    payment_callback_drop_rate: float = 0.0
    payment_callback_duplicate_rate: float = 0.0


@dataclass(frozen=True)
class ServiceUrlSettings:
    api_base_url: str = "http://management-api:8000"
    inventory_base_url: str = "http://inventory-mock:8001"
    payment_base_url: str = "http://payment-mock:8002"
    logistics_base_url: str = "http://logistics-mock:8003"


@dataclass(frozen=True)
class AppSettings:
    app_env: str
    postgres: PostgresSettings
    temporal: TemporalSettings
    worker: WorkerSettings
    mock: MockSettings
    services: ServiceUrlSettings

    @classmethod
    def from_mapping(cls, values: Optional[Mapping[str, str]] = None) -> "AppSettings":
        source = os.environ if values is None else values
        return cls(
            app_env=source.get("APP_ENV", "local"),
            postgres=PostgresSettings(
                host=source.get("POSTGRES_HOST", "postgres"),
                port=_int(source.get("POSTGRES_PORT"), 5432),
                database=source.get("POSTGRES_DB", "async_shop"),
                user=source.get("POSTGRES_USER", "async_shop"),
                password=source.get("POSTGRES_PASSWORD", "async_shop"),
            ),
            temporal=TemporalSettings(
                address=source.get("TEMPORAL_ADDRESS", "temporal:7233"),
                namespace=source.get("TEMPORAL_NAMESPACE", "default"),
                order_task_queue=source.get("TEMPORAL_ORDER_TASK_QUEUE", "orders"),
            ),
            worker=WorkerSettings(
                pool_size=_int(source.get("WORKER_POOL_SIZE"), 4),
                inventory_activity_concurrency=_int(
                    source.get("INVENTORY_ACTIVITY_CONCURRENCY"), 8
                ),
                payment_activity_concurrency=_int(source.get("PAYMENT_ACTIVITY_CONCURRENCY"), 8),
                logistics_activity_concurrency=_int(
                    source.get("LOGISTICS_ACTIVITY_CONCURRENCY"), 8
                ),
            ),
            mock=MockSettings(
                average_delay_ms=_int(source.get("MOCK_AVERAGE_DELAY_MS"), 100),
                random_delay_ms=_int(source.get("MOCK_RANDOM_DELAY_MS"), 250),
                failure_rate=_float(source.get("MOCK_FAILURE_RATE"), 0.0),
                timeout_rate=_float(source.get("MOCK_TIMEOUT_RATE"), 0.0),
                payment_callback_drop_rate=_float(
                    source.get("PAYMENT_CALLBACK_DROP_RATE"), 0.0
                ),
                payment_callback_duplicate_rate=_float(
                    source.get("PAYMENT_CALLBACK_DUPLICATE_RATE"), 0.0
                ),
            ),
            services=ServiceUrlSettings(
                api_base_url=source.get("API_BASE_URL", "http://management-api:8000"),
                inventory_base_url=source.get("INVENTORY_BASE_URL", "http://inventory-mock:8001"),
                payment_base_url=source.get("PAYMENT_BASE_URL", "http://payment-mock:8002"),
                logistics_base_url=source.get("LOGISTICS_BASE_URL", "http://logistics-mock:8003"),
            ),
        )


def _int(value: Optional[str], default: int) -> int:
    if value is None or value == "":
        return default
    return int(value)


def _float(value: Optional[str], default: float) -> float:
    if value is None or value == "":
        return default
    return float(value)
