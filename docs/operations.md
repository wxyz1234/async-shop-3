# 运维手册

本文档描述当前服务化版本的本地启动、故障注入、Temporal 调试和失败订单重放思路。

## 本地启动

1. 同步依赖：

   ```bash
   uv sync
   ```

2. 启动基础设施和服务：

   ```bash
   docker compose up -d postgres temporal temporal-ui management-api workflow-worker inventory-mock payment-mock logistics-mock
   ```

3. 验证管理 API 健康检查：

   ```bash
   curl http://localhost:8000/health
   ```

   当前管理 API 已暴露 `/health`。共享健康检查 payload 构造逻辑位于
   `async_shop_shared.observability.build_health_payload`，后续接入真实依赖探测时应复用该结构。

4. 打开 Temporal UI：

   - 地址：`http://localhost:8080`
   - Namespace：`default`
   - 任务队列：`orders`

5. 运行默认端到端测试。默认测试使用内存 Activity Gateway，不要求 Docker 或 Temporal 已启动：

   ```bash
   /Users/renziyu/.local/bin/uv run pytest tests/e2e
   ```

6. 真实服务启动后，可以开启 Docker/Temporal 级别 e2e：

   ```bash
   ASYNC_SHOP_REAL_E2E=1 /Users/renziyu/.local/bin/uv run pytest tests/e2e/test_order_workflows_real_services.py
   ```

## 故障注入

Mock 服务通过环境变量和后续 `/__mock/profile` 接口表达故障模型。当前配置入口在
`async_shop_shared.config.MockSettings`，Docker Compose 已为支付回调预留以下变量：

- `MOCK_FAILURE_RATE`：模拟第三方 5xx 或业务失败概率。
- `MOCK_TIMEOUT_RATE`：模拟调用超时概率。
- `MOCK_AVERAGE_DELAY_MS`：平均延迟。
- `MOCK_RANDOM_DELAY_MS`：随机延迟范围。
- `PAYMENT_CALLBACK_DROP_RATE`：支付回调丢失概率。
- `PAYMENT_CALLBACK_DUPLICATE_RATE`：支付回调重复概率。

本地验证支付回调丢失兜底时，可以将 `payment-mock` 的
`PAYMENT_CALLBACK_DROP_RATE` 调高到 `1.0`，重启服务后观察工作流是否通过账单查询继续推进。
如果只需要验证补偿路径，优先使用 `tests/workflows/test_order_workflow.py` 中的脚本化 Activity Gateway，
这样不会依赖外部容器状态。

## Temporal 调试

排查订单链路时按同一个 `order_id` 对齐三类信息：

1. Temporal UI 中的 Workflow Id，例如 `OrderWorkflow/order-1001`。
2. API 查询或数据库 `orders.order_events` 中的订单状态。
3. 结构化日志中的 `order_id`、`workflow_id`、`run_id`、`activity`、`state` 字段。

建议的调试步骤：

1. 在 Temporal UI 搜索 `workflow_id`，确认当前 Workflow 是否仍在运行、失败或已完成。
2. 查看 History，定位最后一个失败的 Activity 名称和异常信息。
3. 用同一个 `order_id` 查询订单状态历史，确认状态是否已经持久化。
4. 按 `run_id` 过滤日志，确认失败发生在首次执行还是重试执行。
5. 如果 History 与数据库状态不一致，以 Workflow History 为编排事实，以 `orders.order_events` 为业务落库事实，
   再检查 `record_order_state` Activity 是否失败或被重试。

## 失败订单重放

失败订单不要直接修改数据库状态后继续推进。推荐思路是先保留原始证据，再通过 Temporal 的重试、重置或新工作流重放：

1. 固化现场：记录 `order_id`、`workflow_id`、`run_id`、失败 Activity、最后业务状态和关联账单/物流单号。
2. 判断幂等边界：确认库存锁、支付账单、物流单是否已经创建；外部副作用只能通过幂等 Activity 再次执行。
3. 临时关闭故障注入：把对应 Mock 的失败率、超时率或回调丢失率恢复为 `0.0`。
4. 优先使用 Temporal Retry 或 Reset 从失败点重放，保留同一订单链路。
5. 如果必须启动新工作流，使用新的 `workflow_id`，并在运维记录中关联原始失败链路。
6. 重放结束后，对齐 Temporal UI、API 查询和数据库 `orders.order_events`，确认最终状态只出现一次。

重放成功的验收标准是：订单最终状态符合业务预期，补偿动作没有重复扣款、重复入库或重复退款，日志链路可以用
`order_id` 串起完整执行过程。

## 服务目录与镜像

运行时镜像由各服务自己的 Dockerfile 构建：

- `services/management_api/Dockerfile`
- `services/workflow_worker/Dockerfile`
- `services/inventory_mock/Dockerfile`
- `services/payment_mock/Dockerfile`
- `services/logistics_mock/Dockerfile`

Docker 构建上下文仍为仓库根目录，以便镜像复制 `services/`、`async_shop_shared/`、`migrations/`
和根依赖文件。容器内部服务发现使用 Compose 服务名：`management-api`、`workflow-worker`、
`inventory-mock`、`payment-mock`、`logistics-mock`。
