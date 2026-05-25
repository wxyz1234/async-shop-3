from dataclasses import dataclass

from services.workflow_worker.app.infrastructure.resource_pool import ActivityCategory
from services.workflow_worker.app.application.policy import ActivityExecutionPolicy


@dataclass(frozen=True)
class ActivityDefinition:
    name: str
    category: ActivityCategory
    idempotency_operation: str
    policy: ActivityExecutionPolicy


def build_activity_registry() -> dict[str, ActivityDefinition]:
    default_policy = ActivityExecutionPolicy()
    definitions = [
        ActivityDefinition(
            "lock_inventory",
            ActivityCategory.INVENTORY,
            "inventory.lock",
            default_policy,
        ),
        ActivityDefinition(
            "cancel_inventory_lock",
            ActivityCategory.INVENTORY,
            "inventory.lock.cancel",
            default_policy,
        ),
        ActivityDefinition(
            "stock_outbound",
            ActivityCategory.INVENTORY,
            "inventory.stock.outbound",
            default_policy,
        ),
        ActivityDefinition(
            "stock_inbound",
            ActivityCategory.INVENTORY,
            "inventory.stock.inbound",
            default_policy,
        ),
        ActivityDefinition(
            "create_payment_bill",
            ActivityCategory.PAYMENT,
            "payment.bill.create",
            default_policy,
        ),
        ActivityDefinition(
            "query_payment_bill",
            ActivityCategory.PAYMENT,
            "payment.bill.query",
            default_policy,
        ),
        ActivityDefinition(
            "refund_payment",
            ActivityCategory.PAYMENT,
            "payment.refund",
            default_policy,
        ),
        ActivityDefinition(
            "start_logistics",
            ActivityCategory.LOGISTICS,
            "logistics.shipment.start",
            default_policy,
        ),
        ActivityDefinition(
            "next_logistics_event",
            ActivityCategory.LOGISTICS,
            "logistics.event.next",
            default_policy,
        ),
        ActivityDefinition(
            "rollback_logistics",
            ActivityCategory.LOGISTICS,
            "logistics.rollback",
            default_policy,
        ),
    ]
    return {definition.name: definition for definition in definitions}
