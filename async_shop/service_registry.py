from dataclasses import dataclass
from typing import Tuple


@dataclass(frozen=True)
class ServiceDefinition:
    name: str
    script_name: str
    entrypoint: str
    port: int


def expected_services() -> Tuple[ServiceDefinition, ...]:
    return (
        ServiceDefinition(
            name="management-api",
            script_name="async-shop-api",
            entrypoint="async_shop.apps.management.main:main",
            port=8000,
        ),
        ServiceDefinition(
            name="worker-pool",
            script_name="async-shop-worker",
            entrypoint="async_shop.apps.worker.main:main",
            port=0,
        ),
        ServiceDefinition(
            name="mock-inventory",
            script_name="async-shop-mock-inventory",
            entrypoint="async_shop.apps.mocks.inventory:main",
            port=8101,
        ),
        ServiceDefinition(
            name="mock-payment",
            script_name="async-shop-mock-payment",
            entrypoint="async_shop.apps.mocks.payment:main",
            port=8102,
        ),
        ServiceDefinition(
            name="mock-logistics",
            script_name="async-shop-mock-logistics",
            entrypoint="async_shop.apps.mocks.logistics:main",
            port=8103,
        ),
    )
