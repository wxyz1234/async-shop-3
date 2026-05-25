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
            entrypoint="services.management_api.app.main:main",
            port=8000,
        ),
        ServiceDefinition(
            name="workflow-worker",
            script_name="async-shop-worker",
            entrypoint="services.workflow_worker.app.main:main",
            port=0,
        ),
        ServiceDefinition(
            name="inventory-mock",
            script_name="async-shop-mock-inventory",
            entrypoint="services.inventory_mock.app.main:main",
            port=8001,
        ),
        ServiceDefinition(
            name="payment-mock",
            script_name="async-shop-mock-payment",
            entrypoint="services.payment_mock.app.main:main",
            port=8002,
        ),
        ServiceDefinition(
            name="logistics-mock",
            script_name="async-shop-mock-logistics",
            entrypoint="services.logistics_mock.app.main:main",
            port=8003,
        ),
    )
