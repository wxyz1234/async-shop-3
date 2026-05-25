# 三方 Mock 服务

三个 Mock 已拆为独立服务：`services/inventory_mock`、`services/payment_mock`、
`services/logistics_mock`。每个服务都有内存领域服务和 FastAPI HTTP 入口，容器端口分别是
8001、8002、8003。

每个 Mock 都暴露：

- `GET /health`：返回服务健康状态。
- `GET /__mock/profile`：读取当前故障注入 profile。
- `PUT /__mock/profile`：替换当前故障注入 profile，并重建内存 HTTP API 实例。
- `GET /__test/orders/{order_id}/activity-log`：返回测试用 activity 日志。

## Profile 字段

- `average_delay_ms`：固定平均延迟。
- `random_delay_ms`：额外随机延迟上限。
- `failure_rate`：基础设施失败率，可映射为 5xx。
- `timeout_rate`：超时失败率。
- `business_failure_rate`：业务失败率，可通过 `PUT /__mock/profile` 写入；当前环境变量默认配置不包含该字段。
- `payment_callback_drop_rate`：支付回调丢失率。
- `payment_callback_duplicate_rate`：支付回调重复率。

## 库存 Mock

领域服务位于 `services.inventory_mock.app.domain.service.InventoryMockService`，HTTP 入口位于
`services.inventory_mock.app.main`。

领域服务支持：

- `seed(sku, quantity)` 初始化库存。
- `lock_stock(order_id, items, idempotency_key)` 锁定库存。
- `cancel_lock(lock_id)` 取消锁定。
- `outbound(lock_id)` 出库。
- `inbound(order_id, items)` 入库。

库存快照用 `stock_of(sku)` 查询，包含 `on_hand`、`available`、`locked`。

HTTP API：

- `POST /locks`：锁定库存；`scenario=inventory_failure` 时返回业务失败。
- `POST /locks/{lock_id}/cancel`：取消库存锁。
- `POST /locks/{lock_id}/outbound`：库存出库。
- `POST /inbound`：库存入库。

## 支付 Mock

领域服务位于 `services.payment_mock.app.domain.service.PaymentMockService`，HTTP 入口位于
`services.payment_mock.app.main`。

领域服务支持：

- `create_bill(order_id, amount_cents, idempotency_key)` 创建账单。
- `query_bill(bill_id)` 查询账单。
- `cancel_bill(bill_id)` 取消待支付账单。
- `mark_paid(bill_id)` / `mark_failed(bill_id)` 模拟支付结果。
- `refund_bill(bill_id, idempotency_key)` 退款。
- `plan_callback(bill_id, status)` 生成不可靠回调计划。

回调计划包含 `delay_ms`、`delivery_count`、`dropped`，用于模拟延迟、重复和丢失。

HTTP API：

- `POST /bills`：创建账单；`scenario=payment_failure` 时标记失败，`scenario=callback_loss` 时保持首次查询兜底路径。
- `GET /bills/{bill_id}`：查询账单。
- `GET /orders/{order_id}/bill`：按订单查询账单，供管理 API 聚合订单详情。
- `POST /bills/{bill_id}/refunds`：退款。

## 物流 Mock

领域服务位于 `services.logistics_mock.app.domain.service.LogisticsMockService`，HTTP 入口位于
`services.logistics_mock.app.main`。

领域服务支持 `OUTBOUND`、`ROLLBACK`、`RETURN` 三种方向：

- `create_shipment(order_id, direction, idempotency_key=None)` 创建物流单。
- `receive_goods(shipment_id)` 收货。
- `update_route(shipment_id, location)` 更新路径。
- `deliver(shipment_id)` 用户收货。
- `return_to_warehouse(shipment_id)` 回仓。
- `events_for(shipment_id)` 查询事件。

HTTP API：

- `POST /shipments`：创建物流单。
- `GET /shipments/{shipment_id}/next-event`：获取下一条物流事件；退货方向返回 `RETURN_DELIVERED`，
  `scenario=shipping_cancel` 时返回 `USER_CANCELLED`。
- `POST /shipments/{shipment_id}/rollback`：记录物流回滚。
