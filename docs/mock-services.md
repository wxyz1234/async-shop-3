# 三方 Mock 服务

阶段四先提供可测试的内存领域服务，不要求运行时强依赖 FastAPI。后续 HTTP 服务可以把
`GET /__mock/profile` 映射到各 mock app 模块的 `get_profile()`，把
`PUT /__mock/profile` 映射到 `put_profile(payload)`。

## Profile 字段

- `average_delay_ms`：固定平均延迟。
- `random_delay_ms`：额外随机延迟上限。
- `failure_rate`：基础设施失败率，可映射为 5xx。
- `timeout_rate`：超时失败率。
- `business_failure_rate`：业务失败率，可映射为成功响应中的业务失败。
- `payment_callback_drop_rate`：支付回调丢失率。
- `payment_callback_duplicate_rate`：支付回调重复率。

## 库存 Mock

`InventoryMockService` 支持：

- `seed(sku, quantity)` 初始化库存。
- `lock_stock(order_id, items, idempotency_key)` 锁定库存。
- `cancel_lock(lock_id)` 取消锁定。
- `outbound(lock_id)` 出库。
- `inbound(order_id, items)` 入库。

库存快照用 `stock_of(sku)` 查询，包含 `on_hand`、`available`、`locked`。

## 支付 Mock

`PaymentMockService` 支持：

- `create_bill(order_id, amount_cents, idempotency_key)` 创建账单。
- `query_bill(bill_id)` 查询账单。
- `cancel_bill(bill_id)` 取消待支付账单。
- `mark_paid(bill_id)` / `mark_failed(bill_id)` 模拟支付结果。
- `refund_bill(bill_id, idempotency_key)` 退款。
- `plan_callback(bill_id, status)` 生成不可靠回调计划。

回调计划包含 `delay_ms`、`delivery_count`、`dropped`，用于模拟延迟、重复和丢失。

## 物流 Mock

`LogisticsMockService` 支持 `OUTBOUND`、`ROLLBACK`、`RETURN` 三种方向：

- `create_shipment(order_id, direction, idempotency_key=None)` 创建物流单。
- `receive_goods(shipment_id)` 收货。
- `update_route(shipment_id, location)` 更新路径。
- `deliver(shipment_id)` 用户收货。
- `return_to_warehouse(shipment_id)` 回仓。
- `events_for(shipment_id)` 查询事件。
