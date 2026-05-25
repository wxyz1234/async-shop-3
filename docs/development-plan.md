# 开发计划与当前状态

## 目标

当前代码已经形成一个可本地测试、可通过 Docker Compose 启动的服务化异步购物付费平台。
开发顺序遵循 DDD 领域建模、BDD 行为描述、TDD 测试驱动、再实现代码。

所有架构、接口或行为修改必须先更新文档，再更新测试或 BDD 用例，最后实现代码。服务边界重构类工作
必须先提交文档专用变更，再提交测试和代码迁移。

## 目标服务结构

运行时服务统一放在 5 个 `services/<service>/` 目录中：

- `services/management_api`
- `services/workflow_worker`
- `services/inventory_mock`
- `services/payment_mock`
- `services/logistics_mock`

每个服务包含 `Dockerfile` 和 `app/`。`app/` 内部按完整 DDD 服务结构展开：
`main.py`、`api/`、`domain/`、`application/`、`infrastructure/`、`config.py`。
跨服务共享代码放入 `async_shop_shared/`，只包含契约、配置、状态模型、数据库基础设施和观测 helper。
旧的 `async_shop.apps.*`、`async_shop.mocks.*`、`async_shop.workflows.*`、`async_shop.worker.*`
以及 `servers/*` 不再作为正式入口。

## 阶段一：项目运行骨架（已实现）

产物：

- 使用 uv 固定 Python 3.14 项目环境，生成并提交 `uv.lock`。
- 初始化 FastAPI 管理服务入口、Temporal Worker 启动入口、三个 Mock 服务入口。
- 增加 Docker Compose：PostgreSQL 18、Temporal、Temporal UI、Management API、Workflow Worker、库存 Mock、支付 Mock、物流 Mock。
- 增加统一配置模块，读取 `.env` 并区分本地、测试、容器环境。

验收：

- `uv sync` 成功。
- `docker compose config` 成功。
- API 服务可打开 `/docs`、`/redoc`、`/openapi.json`。
- Worker 可以连接本地 Temporal。

## 阶段二：领域模型与数据库（已实现）

产物：

- 建立 DDD 目录结构：订单、商家商品、履约适配器、工作流、共享内核。
- 设计 PostgreSQL 单库多 schema：`commerce`、`orders`、`inventory_mock`、`payment_mock`、`logistics_mock`、`ops`。
- 引入迁移工具，创建订单、订单项、订单事件、商品、库存、支付账单、物流单基础表。
- 实现订单状态持久化 Activity，确保状态更新幂等。

验收：

- 数据库迁移可重复执行。
- 创建订单后可以写入订单表和订单事件表。
- Workflow 每次状态流转都会落库。

## 阶段三：管理 API（已实现）

产物：

- `POST /api/v1/orders`：创建订单并启动 `OrderWorkflow`。
- `GET /api/v1/orders/{order_id}`：查询订单状态、状态历史、失败原因、账单和物流信息。
- `POST /api/v1/orders/{order_id}/cancel`：向 `OrderWorkflow` 发送取消 Signal。
- `POST /api/v1/orders/{order_id}/returns`：为已完成订单启动 `ReturnRefundWorkflow`。
- `POST /api/v1/payment-callbacks/mock`：接收支付 Mock 回调并转发 Signal。

验收：

- OpenAPI 展示所有接口、请求体、响应体和错误模型。
- API 创建订单后可以在 Temporal UI 中看到 workflow。
- 查询接口返回数据库中的最新状态。

## 阶段四：三方 Mock 服务（已实现）

产物：

- 库存 Mock：库存锁定、取消锁定、出库、入库。
- 支付 Mock：发起账单、查询账单、取消账单、退款、不可靠回调。
- 物流 Mock：收到货物、路径更新、用户收货、用户取消、物流回退、货物回仓。
- 每个 Mock 支持 `GET /__mock/profile` 与 `PUT /__mock/profile`，配置平均延迟、随机延迟、错误率、超时率、业务失败率。

验收：

- 可以通过配置模拟固定延迟、随机延迟、超时、5xx、业务失败。
- 支付 Mock 可以模拟回调丢失、重复回调、延迟回调。
- Workflow Activity 调用 Mock 服务时能触发对应补偿路径。

## 阶段五：Worker 与资源池（已实现）

产物：

- Worker 进程按配置启动多个 task queue consumer。
- 资源池限制库存、支付、物流 Activity 并发，避免无限并发压垮 Mock 或真实第三方。
- 增加 Activity 重试策略、超时策略、幂等键生成规则。
- 增加 Worker 健康检查和运行指标日志。

验收：

- 可以配置 Worker 数量和每类 Activity 并发。
- Activity 重试不会导致重复扣款、重复入库、重复退款。
- 单个 Mock 服务故障时，订单进入预期失败或补偿状态。

## 阶段六：端到端测试（已实现）

产物：

- 将 `features/order-workflows.feature` 的 BDD 场景映射到 pytest 测试。
- 增加 API 层集成测试、Workflow 测试、Mock 故障注入测试。
- 增加 Docker Compose 级别的本地端到端测试脚本。

验收：

- 正常下单完成。
- 支付失败释放库存锁。
- 库存锁定失败不创建支付账单。
- 运输中取消会物流回退、库存入库、支付退款。
- 完成后退货会逆向物流、库存入库、支付退款。
- 支付回调丢失时，Workflow 通过账单查询兜底。

## 阶段七：可观测性与运维文档（已实现基础版）

产物：

- 增加结构化日志，日志字段包含 `order_id`、`workflow_id`、`run_id`、`activity`、`state`。
- 增加健康检查接口和基础指标。
- 编写本地启动、故障注入、调试 Temporal、重放失败订单的运维文档。

验收：

- 通过日志可以追踪一笔订单的完整链路。
- Temporal UI、API 查询和数据库订单事件能互相对齐。
- 新开发者按文档可以在本地启动并跑通一笔订单。

## 开发规则

- 每个行为先写 BDD 场景，再写 pytest 测试，确认失败后再实现。
- Workflow 只做编排；所有外部副作用必须放入 Activity。
- Activity 必须幂等；外部副作用要使用稳定业务键，例如订单号、库存锁号、账单号或物流单号。
- Mock 服务不能绕过 HTTP 边界，后续替换真实第三方时只替换适配器配置。
- 不实现安全认证，直到业务链路、补偿链路和故障注入全部稳定。
