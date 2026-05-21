from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional


class OrderState(str, Enum):
    CREATED = "CREATED"
    INVENTORY_LOCKED = "INVENTORY_LOCKED"
    PAYMENT_PENDING = "PAYMENT_PENDING"
    PAID = "PAID"
    STOCK_OUTBOUND = "STOCK_OUTBOUND"
    SHIPPING = "SHIPPING"
    DELIVERED = "DELIVERED"
    COMPLETED = "COMPLETED"
    INVENTORY_LOCK_FAILED = "INVENTORY_LOCK_FAILED"
    PAYMENT_FAILED = "PAYMENT_FAILED"
    CANCEL_REQUESTED = "CANCEL_REQUESTED"
    LOGISTICS_ROLLING_BACK = "LOGISTICS_ROLLING_BACK"
    RETURNED_TO_WAREHOUSE = "RETURNED_TO_WAREHOUSE"
    RETURN_REQUESTED = "RETURN_REQUESTED"
    RETURN_SHIPPING = "RETURN_SHIPPING"
    RETURN_DELIVERED = "RETURN_DELIVERED"
    STOCK_INBOUND = "STOCK_INBOUND"
    REFUNDING = "REFUNDING"
    REFUND_COMPLETED = "REFUND_COMPLETED"


class PaymentStatus(str, Enum):
    PENDING = "PENDING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


class LogisticsDirection(str, Enum):
    OUTBOUND = "OUTBOUND"
    ROLLBACK = "ROLLBACK"
    RETURN = "RETURN"


class LogisticsEventType(str, Enum):
    ROUTE_UPDATED = "ROUTE_UPDATED"
    DELIVERED = "DELIVERED"
    USER_CANCELLED = "USER_CANCELLED"
    RETURN_DELIVERED = "RETURN_DELIVERED"


@dataclass(frozen=True)
class OrderCommand:
    order_id: str
    payment_poll_limit: int = 3
    logistics_event_limit: int = 10


@dataclass(frozen=True)
class ReturnCommand:
    order_id: str
    bill_id: str
    logistics_event_limit: int = 10


@dataclass(frozen=True)
class InventoryLockResult:
    success: bool
    lock_id: Optional[str] = None
    reason: Optional[str] = None


@dataclass(frozen=True)
class PaymentBillResult:
    bill_id: str


@dataclass(frozen=True)
class LogisticsShipmentResult:
    shipment_id: str
    direction: LogisticsDirection


@dataclass(frozen=True)
class LogisticsOutcome:
    event_type: LogisticsEventType


@dataclass(frozen=True)
class WorkflowResult:
    order_id: str
    final_state: OrderState
    state_history: List[OrderState] = field(default_factory=list)
    bill_id: Optional[str] = None
    shipment_id: Optional[str] = None
    reason: Optional[str] = None
