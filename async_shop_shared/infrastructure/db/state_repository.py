from typing import Protocol

from async_shop_shared.workflows.models import OrderState


class AsyncConnection(Protocol):
    async def execute(self, sql: str, *args: object) -> object:
        ...


class OrderStateRepository:
    def __init__(self, connection: AsyncConnection):
        self._connection = connection

    async def record_state(
        self,
        order_id: str,
        state: OrderState,
        workflow_id: str,
        run_id: str,
    ) -> None:
        await self._connection.execute(
            """
            INSERT INTO orders.order_events (order_id, state, workflow_id, run_id)
            VALUES ($1, $2, $3, $4)
            ON CONFLICT (order_id, state, workflow_id, run_id) DO NOTHING
            """,
            order_id,
            state.value,
            workflow_id,
            run_id,
        )
