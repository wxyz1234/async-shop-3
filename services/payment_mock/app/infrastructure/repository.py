from typing import Any, Awaitable, Callable

from async_shop_shared.config import PostgresSettings
from async_shop_shared.infrastructure.db.migrations import apply_migrations
from services.payment_mock.app.domain.service import CallbackPlan, PaymentBill, RefundResult


class PostgresPaymentPersistence:
    def __init__(self, settings: PostgresSettings) -> None:
        self._settings = settings

    async def record_payment_bill(self, bill: PaymentBill) -> None:
        await self._with_connection(self._record_payment_bill)(bill)

    async def record_payment_refund(self, refund: RefundResult) -> None:
        await self._with_connection(self._record_payment_refund)(refund)

    async def record_payment_callback(self, callback: CallbackPlan) -> None:
        await self._with_connection(self._record_payment_callback)(callback)

    async def _record_payment_bill(self, connection: Any, bill: PaymentBill) -> None:
        await connection.execute(
            """
            INSERT INTO payment_mock.payment_bills (
                bill_id, order_id, amount_cent, currency, state, updated_at
            )
            VALUES ($1, $2, $3, 'CNY', $4, now())
            ON CONFLICT (bill_id) DO UPDATE SET
                order_id = EXCLUDED.order_id,
                amount_cent = EXCLUDED.amount_cent,
                currency = EXCLUDED.currency,
                state = EXCLUDED.state,
                updated_at = now()
            """,
            bill.bill_id,
            bill.order_id,
            bill.amount_cents,
            bill.status.value,
        )

    async def _record_payment_refund(self, connection: Any, refund: RefundResult) -> None:
        await connection.execute(
            """
            INSERT INTO payment_mock.payment_refunds (refund_id, bill_id, state)
            VALUES ($1, $2, $3)
            ON CONFLICT (refund_id) DO UPDATE SET
                bill_id = EXCLUDED.bill_id,
                state = EXCLUDED.state
            """,
            refund.refund_id,
            refund.bill_id,
            refund.status.value,
        )

    async def _record_payment_callback(self, connection: Any, callback: CallbackPlan) -> None:
        await connection.execute(
            """
            INSERT INTO payment_mock.payment_callbacks (
                callback_id, bill_id, state, delivered
            )
            VALUES ($1, $2, $3, $4)
            ON CONFLICT (callback_id) DO UPDATE SET
                bill_id = EXCLUDED.bill_id,
                state = EXCLUDED.state,
                delivered = EXCLUDED.delivered
            """,
            callback.event_id,
            callback.bill_id,
            callback.status.value,
            not callback.dropped and callback.delivery_count > 0,
        )

    def _with_connection(
        self,
        callback: Callable[..., Awaitable[Any]],
    ) -> Callable[..., Awaitable[Any]]:
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            import asyncpg

            connection = await asyncpg.connect(
                host=self._settings.host,
                port=self._settings.port,
                database=self._settings.database,
                user=self._settings.user,
                password=self._settings.password,
            )
            try:
                await apply_migrations(connection)
                return await callback(connection, *args, **kwargs)
            finally:
                await connection.close()

        return wrapper
