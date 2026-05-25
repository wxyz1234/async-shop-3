import unittest

from services.inventory_mock.app.domain.service import (
    InsufficientStock,
    InventoryLock,
    InventoryLockStatus,
    InventoryMockService,
    StockSnapshot,
)
from services.inventory_mock.app.infrastructure.repository import PostgresInventoryStore
from services.logistics_mock.app.domain.service import (
    LogisticsDirection,
    LogisticsEvent,
    LogisticsEventType,
    LogisticsMockService,
    Shipment,
)
from services.logistics_mock.app.infrastructure.repository import PostgresLogisticsStore
from services.payment_mock.app.domain.service import (
    CallbackPlan,
    PaymentBill,
    PaymentMockService,
    PaymentStatus,
    RefundResult,
)
from services.payment_mock.app.infrastructure.repository import PostgresPaymentStore
from async_shop_shared.config import PostgresSettings


class FakeInventoryStore:
    def __init__(self) -> None:
        self.stocks: dict[str, StockSnapshot] = {}
        self.locks: dict[str, InventoryLock] = {}
        self.inbound_orders: list[str] = []

    async def seed_stock(self, sku: str, quantity: int) -> None:
        self.stocks[sku] = StockSnapshot(sku, quantity, quantity, 0)

    async def stock_of(self, sku: str) -> StockSnapshot:
        return self.stocks.get(sku, StockSnapshot(sku, 0, 0, 0))

    async def lock_stock(
        self,
        order_id: str,
        items: dict[str, int],
        lock_id: str,
    ) -> InventoryLock:
        existing = self.locks.get(lock_id)
        if existing is not None:
            return existing
        for sku, quantity in items.items():
            snapshot = await self.stock_of(sku)
            if snapshot.available < quantity:
                raise InsufficientStock(f"insufficient stock for {sku}")
            self.stocks[sku] = StockSnapshot(
                sku,
                snapshot.on_hand,
                snapshot.available - quantity,
                snapshot.locked + quantity,
            )
        lock = InventoryLock(lock_id, order_id, dict(items))
        self.locks[lock_id] = lock
        return lock

    async def cancel_lock(self, lock_id: str) -> InventoryLock:
        lock = self.locks[lock_id]
        if lock.status == InventoryLockStatus.CANCELLED:
            return lock
        for sku, quantity in lock.items.items():
            snapshot = await self.stock_of(sku)
            self.stocks[sku] = StockSnapshot(
                sku,
                snapshot.on_hand,
                snapshot.available + quantity,
                snapshot.locked - quantity,
            )
        lock.status = InventoryLockStatus.CANCELLED
        return lock

    async def outbound(self, lock_id: str) -> InventoryLock:
        lock = self.locks[lock_id]
        if lock.status == InventoryLockStatus.OUTBOUND:
            return lock
        for sku, quantity in lock.items.items():
            snapshot = await self.stock_of(sku)
            self.stocks[sku] = StockSnapshot(
                sku,
                snapshot.on_hand - quantity,
                snapshot.available,
                snapshot.locked - quantity,
            )
        lock.status = InventoryLockStatus.OUTBOUND
        return lock

    async def inbound(self, order_id: str, items: dict[str, int]) -> None:
        self.inbound_orders.append(order_id)
        for sku, quantity in items.items():
            snapshot = await self.stock_of(sku)
            self.stocks[sku] = StockSnapshot(
                sku,
                snapshot.on_hand + quantity,
                snapshot.available + quantity,
                snapshot.locked,
            )

    async def activity_log(self, order_id: str) -> dict[str, list[str]]:
        return {
            "cancelled_inventory_locks": [
                lock.lock_id
                for lock in self.locks.values()
                if lock.order_id == order_id and lock.status == InventoryLockStatus.CANCELLED
            ],
            "created_payment_bills": [],
            "outbound_orders": [
                lock.order_id
                for lock in self.locks.values()
                if lock.order_id == order_id and lock.status == InventoryLockStatus.OUTBOUND
            ],
            "inbound_orders": [value for value in self.inbound_orders if value == order_id],
            "started_shipments": [],
            "rolled_back_shipments": [],
            "refunded_bills": [],
        }


class FakePaymentStore:
    def __init__(self) -> None:
        self.bills: dict[str, PaymentBill] = {}
        self.scenarios: dict[str, str] = {}
        self.query_counts: dict[str, int] = {}
        self.refunds: dict[str, RefundResult] = {}
        self.callbacks: dict[str, CallbackPlan] = {}

    async def create_bill(
        self,
        order_id: str,
        amount_cents: int,
        bill_id: str,
        scenario: str,
    ) -> PaymentBill:
        bill = self.bills.get(bill_id)
        if bill is None:
            bill = PaymentBill(bill_id, order_id, amount_cents)
            self.bills[bill_id] = bill
            self.scenarios[bill_id] = scenario
        return bill

    async def get_bill(self, bill_id: str) -> PaymentBill | None:
        return self.bills.get(bill_id)

    async def get_bill_for_order(self, order_id: str) -> PaymentBill | None:
        return next((bill for bill in self.bills.values() if bill.order_id == order_id), None)

    async def set_bill_status(self, bill_id: str, status: PaymentStatus) -> PaymentBill:
        bill = self.bills[bill_id]
        bill.status = status
        return bill

    async def bill_scenario(self, bill_id: str) -> str:
        return self.scenarios.get(bill_id, "normal")

    async def record_bill_query(self, bill_id: str) -> int:
        previous = self.query_counts.get(bill_id, 0)
        self.query_counts[bill_id] = previous + 1
        return previous

    async def create_refund(self, refund_id: str, bill_id: str) -> RefundResult:
        refund = self.refunds.get(refund_id)
        if refund is None:
            refund = RefundResult(refund_id, bill_id, PaymentStatus.REFUNDED)
            self.refunds[refund_id] = refund
        return refund

    async def record_callback(self, callback: CallbackPlan) -> None:
        self.callbacks[callback.event_id] = callback

    async def activity_log(self, order_id: str) -> dict[str, list[str]]:
        bill = await self.get_bill_for_order(order_id)
        bill_id = bill.bill_id if bill is not None else None
        return {
            "cancelled_inventory_locks": [],
            "created_payment_bills": [order_id] if bill is not None else [],
            "outbound_orders": [],
            "inbound_orders": [],
            "started_shipments": [],
            "rolled_back_shipments": [],
            "refunded_bills": [
                refund.bill_id
                for refund in self.refunds.values()
                if bill_id is not None and refund.bill_id == bill_id
            ],
        }


class FakeLogisticsStore:
    def __init__(self) -> None:
        self.shipments: dict[str, Shipment] = {}
        self.scenarios: dict[str, str] = {}
        self.events: dict[str, list[LogisticsEvent]] = {}

    async def create_shipment(
        self,
        order_id: str,
        direction: LogisticsDirection,
        shipment_id: str,
        scenario: str,
    ) -> Shipment:
        shipment = self.shipments.get(shipment_id)
        if shipment is None:
            shipment = Shipment(shipment_id, order_id, direction)
            self.shipments[shipment_id] = shipment
            self.scenarios[shipment_id] = scenario
            await self.record_event(
                LogisticsEvent(shipment_id, LogisticsEventType.CREATED, "shipment created")
            )
        return shipment

    async def get_shipment(self, shipment_id: str) -> Shipment | None:
        return self.shipments.get(shipment_id)

    async def shipment_scenario(self, shipment_id: str) -> str:
        return self.scenarios.get(shipment_id, "normal")

    async def record_event(self, event: LogisticsEvent) -> None:
        self.events.setdefault(event.shipment_id, []).append(event)

    async def events_for(self, shipment_id: str) -> list[LogisticsEvent]:
        return [
            event
            for event in self.events.get(shipment_id, [])
            if event.event_type != LogisticsEventType.CREATED
        ]

    async def activity_log(self, order_id: str) -> dict[str, list[str]]:
        shipments = [
            shipment for shipment in self.shipments.values() if shipment.order_id == order_id
        ]
        return {
            "cancelled_inventory_locks": [],
            "created_payment_bills": [],
            "outbound_orders": [],
            "inbound_orders": [],
            "started_shipments": [shipment.direction.value for shipment in shipments],
            "rolled_back_shipments": [
                event.shipment_id
                for shipment in shipments
                for event in self.events.get(shipment.shipment_id, [])
                if event.event_type == LogisticsEventType.ROLLED_BACK
            ],
            "refunded_bills": [],
        }


class FakeTransaction:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return False


class FakeConnection:
    def __init__(self) -> None:
        self.calls = []

    async def execute(self, sql, *args):
        self.calls.append((sql, args))

    async def fetchrow(self, sql, *args):
        self.calls.append((sql, args))
        return None

    async def fetch(self, sql, *args):
        self.calls.append((sql, args))
        return []

    def transaction(self):
        return FakeTransaction()


class MockPostgresPersistenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_inventory_queries_state_from_shared_store_across_service_instances(self):
        store = FakeInventoryStore()
        writer = InventoryMockService(store)
        reader = InventoryMockService(store)

        await writer.seed("sku-1", 10)
        lock = await writer.lock_stock("order-1", {"sku-1": 3}, "lock-order-1")
        await writer.cancel_lock(lock.lock_id)

        self.assertEqual(10, (await reader.stock_of("sku-1")).available)
        self.assertEqual(
            ["lock-order-1"],
            (await reader.activity_log("order-1"))["cancelled_inventory_locks"],
        )

    async def test_payment_queries_bills_and_logs_from_shared_store_across_instances(self):
        store = FakePaymentStore()
        writer = PaymentMockService(store)
        reader = PaymentMockService(store)

        bill = await writer.create_bill("order-1", 1299, "bill-order-1", scenario="normal")
        await writer.mark_paid(bill.bill_id)
        await writer.refund_bill(bill.bill_id, "refund-bill-order-1")

        self.assertEqual(PaymentStatus.REFUNDED, (await reader.query_bill(bill.bill_id)).status)
        self.assertEqual(bill.bill_id, (await reader.bill_for_order("order-1")).bill_id)
        self.assertEqual(["bill-order-1"], (await reader.activity_log("order-1"))["refunded_bills"])

    async def test_logistics_queries_shipments_and_logs_from_shared_store_across_instances(self):
        store = FakeLogisticsStore()
        writer = LogisticsMockService(store)
        reader = LogisticsMockService(store)

        shipment = await writer.create_shipment(
            "order-1",
            LogisticsDirection.OUTBOUND,
            idempotency_key="ship-order-1-outbound",
            scenario="shipping_cancel",
        )
        await writer.rollback(shipment.shipment_id)

        self.assertEqual(
            LogisticsEventType.ROLLED_BACK,
            (await reader.next_event(shipment.shipment_id)).event_type,
        )
        self.assertEqual(
            ["ship-order-1-outbound"],
            (await reader.activity_log("order-1"))["rolled_back_shipments"],
        )

    async def test_inventory_postgres_store_reads_and_writes_inventory_tables(self):
        connection = FakeConnection()
        repository = PostgresInventoryStore(PostgresSettings())

        await repository._stock_of(connection, "sku-1")
        await repository._seed_stock(connection, "sku-1", 10)
        await repository._activity_log(connection, "order-1")

        statements = "\n".join(sql for sql, _ in connection.calls)
        self.assertIn("FROM inventory_mock.stocks", statements)
        self.assertIn("INSERT INTO inventory_mock.stocks", statements)
        self.assertIn("FROM inventory_mock.inventory_locks", statements)
        self.assertIn("FROM inventory_mock.inventory_movements", statements)

    async def test_payment_postgres_store_reads_and_writes_payment_tables(self):
        connection = FakeConnection()
        repository = PostgresPaymentStore(PostgresSettings())

        await repository._get_bill(connection, "bill-order-1")
        await repository._create_refund(connection, "refund-bill-order-1", "bill-order-1")
        await repository._activity_log(connection, "order-1")

        statements = "\n".join(sql for sql, _ in connection.calls)
        self.assertIn("FROM payment_mock.payment_bills", statements)
        self.assertIn("payment_mock.payment_refunds", statements)

    async def test_logistics_postgres_store_reads_and_writes_logistics_tables(self):
        connection = FakeConnection()
        repository = PostgresLogisticsStore(PostgresSettings())

        await repository._get_shipment(connection, "ship-order-1-outbound")
        await repository._events_for(connection, "ship-order-1-outbound")
        await repository._activity_log(connection, "order-1")

        statements = "\n".join(sql for sql, _ in connection.calls)
        self.assertIn("FROM logistics_mock.shipments", statements)
        self.assertIn("FROM logistics_mock.shipment_events", statements)


if __name__ == "__main__":
    unittest.main()
