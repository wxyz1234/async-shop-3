# 可观测性说明

当前版本提供结构化日志事件构造、健康检查 payload 构造和基础指标快照对象。实现位于
`async_shop_shared/observability`，仅使用 Python 标准库。

## 结构化日志

所有订单链路日志都应带上以下字段：

- `order_id`：业务订单号。
- `workflow_id`：Temporal Workflow Id。
- `run_id`：Temporal Run Id，用来区分重试、Reset 或 Continue-As-New 后的执行。
- `activity`：当前 Activity 名称；工作流级事件可以使用 `workflow`。
- `state`：订单状态或当前业务状态。

示例：

```python
from async_shop_shared.observability import build_structured_log_event

event = build_structured_log_event(
    event="order.state.changed",
    order_id="order-1001",
    workflow_id="OrderWorkflow/order-1001",
    run_id="run-abc",
    activity="record_order_state",
    state="PAID",
    message="订单状态已持久化",
)
```

返回值是可 JSON 序列化的 `dict`，可以直接交给 stdlib `logging`：

```python
import json
import logging

logging.getLogger("async_shop.orders").info(json.dumps(event, ensure_ascii=False))
```

日志查询建议：

1. 先按 `order_id` 找到完整业务链路。
2. 再按 `workflow_id` 和 `run_id` 对齐 Temporal UI 的一次具体运行。
3. 最后按 `activity` 定位失败发生在库存、支付、物流还是状态持久化。

## 健康检查

健康检查 payload 由 `build_health_payload` 生成，统一包含服务名、环境、依赖检查结果和基础指标：

```python
from async_shop_shared.observability import MetricsSnapshot, build_health_payload

payload = build_health_payload(
    service="management-api",
    environment="local",
    checks={"postgres": True, "temporal": False},
    metrics=MetricsSnapshot(open_workflows=3, queued_activities=4),
)
```

规则：

- 所有依赖为 True 时，`status` 为 `ok`。
- 任一依赖为 False 时，`status` 为 `degraded`。
- 未提供依赖检查时，最小健康状态为 `ok`。
- `checks` 中的布尔值会转换为面向接口的 `ok` 或 `failed`。

当前管理 API 的 `/health` 返回 `{"status": "ok", "env": ...}`，Workflow Worker 的
`/health/worker` 返回 `{"status": "ok", "task_queue": ...}`。`build_health_payload` 是共享构造器；
后续接入 Postgres、Temporal 和 Worker 真实探测时，应保持上述 payload 字段稳定，方便监控和测试复用。

## 基础指标

`MetricsSnapshot` 是一个不可变快照对象，用于在日志或健康检查中输出当前运行指标：

- `orders_started`：启动订单数。
- `orders_completed`：完成订单数。
- `orders_failed`：失败订单数。
- `order_failure_rate`：订单失败率。
- `activities_started`：Activity 启动次数。
- `activities_failed`：Activity 失败次数。
- `activity_failure_rate`：Activity 失败率。
- `open_workflows`：当前未完成工作流数量。
- `queued_activities`：排队中的 Activity 数量。

示例：

```python
snapshot = MetricsSnapshot(
    orders_started=100,
    orders_completed=94,
    orders_failed=3,
    activities_started=420,
    activities_failed=5,
    open_workflows=3,
    queued_activities=1,
)

metrics = snapshot.to_dict()
```

失败率在分母为 0 时返回 `0.0`，否则保留四位小数，避免健康检查因为冷启动指标为空而报错。

## 关联排查

一次订单排查应能在三个视角互相对齐：

- Temporal UI：查看 `workflow_id`、`run_id` 和 Activity History。
- API 或数据库：查看订单当前状态和 `orders.order_events` 状态历史。
- 日志：用 `order_id` 串起业务链路，再用 `activity` 和 `state` 定位失败点。

当三者不一致时，先确认状态持久化 Activity 是否执行成功，再判断是否需要 Temporal Retry、Reset 或人工重放。
