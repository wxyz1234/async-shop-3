import pathlib
import unittest

from async_shop_shared.domain.commerce.models import Merchant, Product, Store
from async_shop_shared.domain.orders.models import Money, Order, OrderItem
from async_shop_shared.infrastructure.db.schema import expected_schema_names, migration_paths
from async_shop_shared.infrastructure.db.state_repository import OrderStateRepository
from async_shop_shared.workflows.models import OrderState


PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[2]


class DomainDatabaseTests(unittest.TestCase):
    def test_order_aggregate_calculates_total_from_items(self):
        order = Order.create(
            order_id="order-1",
            user_id="user-1",
            merchant_id="merchant-1",
            items=[
                OrderItem(product_id="sku-1", quantity=2, unit_price=Money.cny_cent(1299)),
                OrderItem(product_id="sku-2", quantity=1, unit_price=Money.cny_cent(500)),
            ],
        )

        self.assertEqual(Money.cny_cent(3098), order.total_amount)
        self.assertEqual(OrderState.CREATED, order.state)

    def test_commerce_entities_keep_merchant_store_product_boundaries(self):
        merchant = Merchant(merchant_id="merchant-1", name="测试商家")
        store = Store(store_id="store-1", merchant_id=merchant.merchant_id, name="主店")
        product = Product(
            product_id="sku-1",
            merchant_id=merchant.merchant_id,
            store_id=store.store_id,
            name="测试商品",
            price=Money.cny_cent(1999),
        )

        self.assertEqual("merchant-1", product.merchant_id)
        self.assertEqual("store-1", product.store_id)
        self.assertEqual(Money.cny_cent(1999), product.price)

    def test_initial_migration_declares_expected_postgresql_schemas(self):
        migrations = migration_paths(PROJECT_ROOT)
        self.assertEqual([PROJECT_ROOT / "migrations" / "0001_initial.sql"], migrations)

        migration_sql = migrations[0].read_text(encoding="utf-8")

        for schema_name in expected_schema_names():
            self.assertIn(f"CREATE SCHEMA IF NOT EXISTS {schema_name};", migration_sql)

        for table_name in [
            "commerce.merchants",
            "commerce.products",
            "orders.orders",
            "orders.order_events",
            "inventory_mock.inventory_locks",
            "payment_mock.payment_bills",
            "logistics_mock.shipments",
            "ops.mock_profiles",
        ]:
            self.assertIn(f"CREATE TABLE IF NOT EXISTS {table_name}", migration_sql)

    def test_order_state_repository_writes_idempotent_order_events(self):
        class FakeConnection:
            def __init__(self):
                self.calls = []

            async def execute(self, sql, *args):
                self.calls.append((sql, args))

        async def run_case():
            connection = FakeConnection()
            repository = OrderStateRepository(connection)

            await repository.record_state("order-1", OrderState.PAID, "workflow-1", "run-1")

            return connection.calls

        calls = self._run_async(run_case())

        self.assertEqual(1, len(calls))
        sql, args = calls[0]
        self.assertIn("INSERT INTO orders.order_events", sql)
        self.assertIn("ON CONFLICT", sql)
        self.assertEqual(("order-1", "PAID", "workflow-1", "run-1"), args)

    def _run_async(self, coroutine):
        import asyncio

        return asyncio.run(coroutine)


if __name__ == "__main__":
    unittest.main()
