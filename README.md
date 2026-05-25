# 异步商城

异步架构购物付费平台，使用 Python 3.14、uv、FastAPI/OpenAPI、Temporal、PostgreSQL 18 和 Docker。

codex太坑爹了，能省则省。
目前没有商人商品的id匹配检查。
目前数据库之间只能靠workflow_id连接，没有直接的id连接（比如order和哪个payment没法直接查）。

当前实现聚焦 Temporal 订单工作流：

- `OrderWorkflow`：下单、库存锁定、支付确认、出库、正向物流、运输中取消补偿。
- `ReturnRefundWorkflow`：订单完成后的退货、逆向物流、库存入库、支付退款。

## 开发命令

```bash
uv sync
uv run pytest
```

当前机器如果尚未安装 `uv`，可以先用系统 Python 运行 stdlib 测试：

```bash
python3 -m unittest tests/workflows/test_order_workflow.py
```

## 服务目录

运行时服务统一放在 `services/` 下，每个服务目录包含自己的 `app/` 和 `Dockerfile`：

- `services/management_api`：管理 API，对外提供订单、取消、退货和支付回调接口。
- `services/workflow_worker`：Temporal Worker，执行订单和退货工作流。
- `services/inventory_mock`：库存 Mock 服务。
- `services/payment_mock`：支付 Mock 服务。
- `services/logistics_mock`：物流 Mock 服务。

每个 `app/` 内按 `api/`、`domain/`、`application/`、`infrastructure/`、`config.py`
展开。跨服务共享的配置、契约、状态模型、数据库基础能力和观测 helper 放在
`async_shop_shared/`；运行服务不再以 `async_shop.apps.*` 作为正式入口。

Docker Compose 服务名使用连字符：`management-api`、`workflow-worker`、
`inventory-mock`、`payment-mock`、`logistics-mock`。

## 管理 API

管理 API 由 `services.management_api.app.main:create_app` 创建 FastAPI 应用，
当前提供：

- `POST /api/v1/orders`
- `GET /api/v1/orders/{order_id}`
- `POST /api/v1/orders/{order_id}/cancel`
- `POST /api/v1/orders/{order_id}/returns`
- `POST /api/v1/payment-callbacks/mock`

API 核心逻辑在 `services.management_api.app.application` 中，可用内存 repository 和
Temporal fake 在没有 FastAPI 依赖的环境中运行单元测试。

## 开发规则

任何架构、接口或行为修改必须先更新对应文档，再更新测试或 BDD 用例，最后实现代码。
重构服务边界时，第一批变更必须是文档专用提交，不混入测试或代码迁移。

## 文档索引

- `docs/architecture.md`：Temporal 工作流架构设计。
- `docs/testing-strategy.md`：BDD 与 TDD 测试策略。
- `docs/development-plan.md`：后续开发计划。
- `features/order-workflows.feature`：订单典型流程的 BDD 描述。
