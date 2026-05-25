from typing import List, Optional

from services.workflow_worker.app.application.activities import ActivityGateway, TemporalActivityGateway
from services.workflow_worker.app.domain.workflows.compat import workflow
from async_shop_shared.workflows.models import (
    LogisticsDirection,
    LogisticsEventType,
    OrderCommand,
    OrderState,
    PaymentStatus,
    WorkflowResult,
)


@workflow.defn
class OrderWorkflow:
    """订单主工作流：编排从下单到完成/退款的整条链路。

    使用 Temporal 编排，把库存锁定、支付、物流等外部依赖封装为 Activity，
    通过 Signal 接收外部异步事件（支付回调、用户取消、物流回调），
    通过 Query 暴露订单当前状态供查询。
    """

    def __init__(self):
        self._history: List[OrderState] = []
        self._payment_status: Optional[PaymentStatus] = None
        self._cancel_requested = False
        self._logistics_event: Optional[LogisticsEventType] = None

    @workflow.signal
    def payment_callback_received(self, status: PaymentStatus) -> None:
        """支付网关异步回调入口：把支付结果推进工作流，避免一直轮询。"""
        self._payment_status = status

    @workflow.signal
    def cancel_requested(self) -> None:
        """用户/管理端发起取消请求；真正的取消处理由主流程根据当前阶段决定。"""
        self._cancel_requested = True

    @workflow.signal
    def logistics_event_received(self, event_type: LogisticsEventType) -> None:
        """物流系统异步推送的事件（在途更新、签收、用户拒收等）。"""
        self._logistics_event = event_type

    @workflow.query
    def current_order_state(self) -> Optional[OrderState]:
        """对外提供订单当前状态查询，返回最近一次状态转换的结果。"""
        if not self._history:
            return None
        return self._history[-1]

    @workflow.run
    async def run(
        self,
        command: OrderCommand,
        activities: Optional[ActivityGateway] = None,
    ) -> WorkflowResult:
        if isinstance(command, dict):
            command = OrderCommand(**command)
        # activities 参数主要为单元测试注入 ScriptedActivityGateway 使用；
        # 生产环境走 TemporalActivityGateway，真正去调度 Temporal Activity。
        activity_gateway = activities or TemporalActivityGateway()

        # ① 订单创建：先把 CREATED 状态落库，保证后续任何步骤失败都有迹可循。
        await self._transition(activity_gateway, command.order_id, OrderState.CREATED)

        # ② 库存预锁：锁失败（如库存不足）直接终止流程，不创建账单也不扣款。
        inventory = await activity_gateway.lock_inventory(command.order_id)
        if not inventory.success:
            await self._transition(
                activity_gateway, command.order_id, OrderState.INVENTORY_LOCK_FAILED
            )
            return self._result(command.order_id, reason=inventory.reason)

        # ③ 库存锁定成功，创建支付账单，进入"等待用户付款"状态。
        await self._transition(activity_gateway, command.order_id, OrderState.INVENTORY_LOCKED)
        payment_bill = await activity_gateway.create_payment_bill(command.order_id)
        await self._transition(activity_gateway, command.order_id, OrderState.PAYMENT_PENDING)

        # ④ 等待支付结果：优先看 Signal 回调，超出轮询上限仍未成功视为失败。
        payment_status = await self._await_payment_status(
            activity_gateway,
            payment_bill.bill_id,
            command.payment_poll_limit,
        )
        if payment_status != PaymentStatus.SUCCEEDED:
            # 支付失败/超时：必须主动释放库存锁，避免库存被长期占用形成"假缺货"。
            if inventory.lock_id is not None:
                await activity_gateway.cancel_inventory_lock(inventory.lock_id)
            await self._transition(activity_gateway, command.order_id, OrderState.PAYMENT_FAILED)
            return self._result(command.order_id, bill_id=payment_bill.bill_id)

        # ⑤ 支付成功，把预锁库存真正出库（扣减实际库存）。
        await self._transition(activity_gateway, command.order_id, OrderState.PAID)
        await activity_gateway.stock_outbound(command.order_id)
        await self._transition(activity_gateway, command.order_id, OrderState.STOCK_OUTBOUND)

        # ⑥ 创建发货单并交给物流系统，进入运输中状态。
        outbound_shipment = await activity_gateway.start_logistics(
            command.order_id,
            LogisticsDirection.OUTBOUND,
        )
        await self._transition(activity_gateway, command.order_id, OrderState.SHIPPING)

        # ⑦ 等待物流终态：要么签收（DELIVERED），要么运输途中被用户取消。
        # 路由更新（ROUTE_UPDATED）属于过程事件，会在内部循环跳过继续等。
        logistics_outcome = await self._await_outbound_logistics(
            activity_gateway,
            outbound_shipment.shipment_id,
            command.logistics_event_limit,
        )
        if logistics_outcome == LogisticsEventType.USER_CANCELLED:
            # 运输途中取消：走"逆向流程"——拦截物流、回库存、再退款，保证数据一致。
            await self._refund_after_shipping_cancel(
                activity_gateway,
                command.order_id,
                outbound_shipment.shipment_id,
                payment_bill.bill_id,
            )
            return self._result(
                command.order_id,
                bill_id=payment_bill.bill_id,
                shipment_id=outbound_shipment.shipment_id,
            )

        # ⑧ 正常路径收尾：签收后置为 DELIVERED，再标记订单完成 COMPLETED。
        await self._transition(activity_gateway, command.order_id, OrderState.DELIVERED)
        await self._transition(activity_gateway, command.order_id, OrderState.COMPLETED)
        return self._result(
            command.order_id,
            bill_id=payment_bill.bill_id,
            shipment_id=outbound_shipment.shipment_id,
        )

    async def _transition(
        self,
        activities: ActivityGateway,
        order_id: str,
        state: OrderState,
    ) -> None:
        # 统一的状态迁移入口：先写内存历史（供 Query 与最终结果使用），
        # 再通过 Activity 把状态持久化到 DB，保证内外视图一致。
        self._history.append(state)
        await activities.record_order_state(order_id, state)

    async def _await_payment_status(
        self,
        activities: ActivityGateway,
        bill_id: str,
        poll_limit: int,
    ) -> PaymentStatus:
        # Signal + 主动轮询的"双保险"：
        # - 正常情况下支付网关回调 payment_callback_received 直接落到 _payment_status；
        # - 万一回调丢失，则按 poll_limit 反查支付单兜底；
        # - 超过上限仍未拿到终态，统一按失败处理，防止订单卡在 PAYMENT_PENDING。
        for _ in range(max(1, poll_limit)):
            if self._payment_status in {PaymentStatus.SUCCEEDED, PaymentStatus.FAILED}:
                return self._payment_status
            queried_status = await activities.query_payment_bill(bill_id)
            if queried_status in {PaymentStatus.SUCCEEDED, PaymentStatus.FAILED}:
                return queried_status
        return PaymentStatus.FAILED

    async def _await_outbound_logistics(
        self,
        activities: ActivityGateway,
        shipment_id: str,
        event_limit: int,
    ) -> LogisticsEventType:
        # 等待发货流程的终态：
        # - cancel_requested Signal 视为用户取消，触发逆向流程；
        # - logistics_event Signal 若为 DELIVERED/USER_CANCELLED 直接返回；
        # - 否则主动拉取下一个物流事件，ROUTE_UPDATED 仅是过程事件需要继续轮询；
        # - 达到 event_limit 仍未拿到终态时，保守地按"用户取消"处理以触发回退兜底。
        for _ in range(max(1, event_limit)):
            if self._cancel_requested:
                return LogisticsEventType.USER_CANCELLED
            if self._logistics_event in {
                LogisticsEventType.DELIVERED,
                LogisticsEventType.USER_CANCELLED,
            }:
                return self._logistics_event
            outcome = await activities.next_logistics_event(
                shipment_id,
                LogisticsDirection.OUTBOUND,
            )
            if outcome.event_type == LogisticsEventType.ROUTE_UPDATED:
                continue
            return outcome.event_type
        return LogisticsEventType.USER_CANCELLED

    async def _refund_after_shipping_cancel(
        self,
        activities: ActivityGateway,
        order_id: str,
        shipment_id: str,
        bill_id: str,
    ) -> None:
        # 运输途中取消的逆向补偿链路，顺序不能乱：
        # 1) 标记取消已受理；
        # 2) 通知物流回滚拦截，避免包裹继续派送；
        # 3) 包裹回到仓库后，把库存重新入库还原可售数量；
        # 4) 最后再发起退款，保证"先有货、后退钱"，避免钱货两空。
        await self._transition(activities, order_id, OrderState.CANCEL_REQUESTED)
        await self._transition(activities, order_id, OrderState.LOGISTICS_ROLLING_BACK)
        await activities.rollback_logistics(shipment_id)
        await self._transition(activities, order_id, OrderState.RETURNED_TO_WAREHOUSE)
        await activities.stock_inbound(order_id)
        await self._transition(activities, order_id, OrderState.STOCK_INBOUND)
        await self._transition(activities, order_id, OrderState.REFUNDING)
        await activities.refund_payment(bill_id)
        await self._transition(activities, order_id, OrderState.REFUND_COMPLETED)

    def _result(
        self,
        order_id: str,
        bill_id: Optional[str] = None,
        shipment_id: Optional[str] = None,
        reason: Optional[str] = None,
    ) -> WorkflowResult:
        # 用 _history 的最后一项作为 final_state，并返回完整的状态轨迹，
        # 方便上游（API、对账、测试）一次性看到整个订单走过的所有状态。
        return WorkflowResult(
            order_id=order_id,
            final_state=self._history[-1],
            state_history=list(self._history),
            bill_id=bill_id,
            shipment_id=shipment_id,
            reason=reason,
        )
