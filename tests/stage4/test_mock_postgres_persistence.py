import unittest

from services.inventory_mock.app.domain.service import InventoryMockService
from services.inventory_mock.app.infrastructure.repository import PostgresInventoryPersistence
from services.logistics_mock.app.domain.service import LogisticsDirection, LogisticsMockService
from services.logistics_mock.app.infrastructure.repository import PostgresLogisticsPersistence
from services.payment_mock.app.domain.service import PaymentMockService, PaymentStatus
from services.payment_mock.app.infrastructure.repository import PostgresPaymentPersistence
from async_shop_shared.config import PostgresSettings


class FakeInventoryPersistence:
    def __init__(self) -> None:
        self.stock_snapshots = []
        self.inventory_locks = []

    async def record_stock_snapshot(self, snapshot):
        self.stock_snapshots.append(snapshot)

    async def record_inventory_lock(self, lock):
        self.inventory_locks.append(lock)


class FakePaymentPersistence:
    def __init__(self) -> None:
        self.bills = []
        self.refunds = []
        self.callbacks = []

    async def record_payment_bill(self, bill):
        self.bills.append(bill)

    async def record_payment_refund(self, refund):
        self.refunds.append(refund)

    async def record_payment_callback(self, callback):
        self.callbacks.append(callback)


class FakeLogisticsPersistence:
    def __init__(self) -> None:
        self.shipments = []
        self.events = []

    async def record_shipment(self, shipment):
        self.shipments.append(shipment)

    async def record_shipment_event(self, event):
        self.events.append(event)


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

    def transaction(self):
        return FakeTransaction()


class MockPostgresPersistenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_inventory_service_persists_stock_and_lock_state_changes(self):
        persistence = FakeInventoryPersistence()
        service = InventoryMockService(persistence=persistence)
        service.seed("sku-1", 10)

        lock = await service.lock_stock(
            order_id="order-1",
            items={"sku-1": 3},
            idempotency_key="lock-order-1",
        )
        await service.cancel_lock(lock.lock_id)

        self.assertEqual(
            [("sku-1", 10, 7, 3), ("sku-1", 10, 10, 0)],
            [
                (snapshot.sku, snapshot.on_hand, snapshot.available, snapshot.locked)
                for snapshot in persistence.stock_snapshots
            ],
        )
        self.assertEqual(
            [("lock-order-1", "LOCKED"), ("lock-order-1", "CANCELLED")],
            [(lock.lock_id, lock.status.value) for lock in persistence.inventory_locks],
        )

    async def test_payment_service_persists_bills_refunds_and_callbacks(self):
        persistence = FakePaymentPersistence()
        service = PaymentMockService(persistence=persistence)

        bill = await service.create_bill("order-1", 1299, "bill-order-1")
        await service.mark_paid(bill.bill_id)
        refund = await service.refund_bill(bill.bill_id, "refund-bill-order-1")
        callback = await service.plan_callback(bill.bill_id, PaymentStatus.REFUNDED)

        self.assertEqual(
            [
                ("bill-order-1", "PENDING"),
                ("bill-order-1", "SUCCEEDED"),
                ("bill-order-1", "REFUNDED"),
            ],
            [(bill.bill_id, bill.status.value) for bill in persistence.bills],
        )
        self.assertEqual(refund, persistence.refunds[0])
        self.assertEqual(callback, persistence.callbacks[0])

    async def test_logistics_service_persists_shipments_and_events(self):
        persistence = FakeLogisticsPersistence()
        service = LogisticsMockService(persistence=persistence)

        shipment = await service.create_shipment(
            "order-1",
            LogisticsDirection.OUTBOUND,
            idempotency_key="ship-order-1-outbound",
        )
        delivered = await service.deliver(shipment.shipment_id)

        self.assertEqual([shipment], persistence.shipments)
        self.assertEqual(
            [("ship-order-1-outbound", "CREATED"), ("ship-order-1-outbound", "USER_RECEIVED")],
            [(event.shipment_id, event.event_type.value) for event in persistence.events],
        )
        self.assertEqual("user received", delivered.message)

    async def test_inventory_postgres_persistence_writes_inventory_tables(self):
        connection = FakeConnection()
        repository = PostgresInventoryPersistence(PostgresSettings())
        service = InventoryMockService()
        service.seed("sku-1", 10)
        lock = await service.lock_stock("order-1", {"sku-1": 3}, "lock-order-1")

        await repository._record_stock_snapshot(connection, service.stock_of("sku-1"))
        await repository._record_inventory_lock(connection, service._locks[lock.lock_id])

        statements = "\n".join(sql for sql, _ in connection.calls)
        self.assertIn("INSERT INTO inventory_mock.stocks", statements)
        self.assertIn("INSERT INTO inventory_mock.inventory_locks", statements)
        self.assertIn("ON CONFLICT (lock_id, product_id)", statements)

    async def test_payment_postgres_persistence_writes_payment_tables(self):
        connection = FakeConnection()
        repository = PostgresPaymentPersistence(PostgresSettings())
        service = PaymentMockService()
        bill = await service.create_bill("order-1", 1299, "bill-order-1")
        await service.mark_paid(bill.bill_id)
        refund = await service.refund_bill(bill.bill_id, "refund-bill-order-1")
        callback = await service.plan_callback(bill.bill_id, PaymentStatus.REFUNDED)

        await repository._record_payment_bill(connection, bill)
        await repository._record_payment_refund(connection, refund)
        await repository._record_payment_callback(connection, callback)

        statements = "\n".join(sql for sql, _ in connection.calls)
        self.assertIn("INSERT INTO payment_mock.payment_bills", statements)
        self.assertIn("INSERT INTO payment_mock.payment_refunds", statements)
        self.assertIn("INSERT INTO payment_mock.payment_callbacks", statements)

    async def test_logistics_postgres_persistence_writes_logistics_tables(self):
        connection = FakeConnection()
        repository = PostgresLogisticsPersistence(PostgresSettings())
        service = LogisticsMockService()
        shipment = await service.create_shipment("order-1", LogisticsDirection.OUTBOUND)
        event = await service.deliver(shipment.shipment_id)

        await repository._record_shipment(connection, shipment)
        await repository._record_shipment_event(connection, event)

        statements = "\n".join(sql for sql, _ in connection.calls)
        self.assertIn("INSERT INTO logistics_mock.shipments", statements)
        self.assertIn("INSERT INTO logistics_mock.shipment_events", statements)
        self.assertIn("UPDATE logistics_mock.shipments", statements)


if __name__ == "__main__":
    unittest.main()
