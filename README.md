# 异步商城

异步架构购物付费平台，使用 Python 3.14、uv、FastAPI/OpenAPI、Temporal、PostgreSQL 18 和 Docker。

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

## 管理 API

阶段三管理 API 由 `async_shop.apps.management.main:create_app` 创建 FastAPI 应用，
当前提供最小可测试版本：

- `POST /api/v1/orders`
- `GET /api/v1/orders/{order_id}`
- `POST /api/v1/orders/{order_id}/cancel`
- `POST /api/v1/orders/{order_id}/returns`
- `POST /api/v1/payment-callbacks/mock`

API 核心逻辑在 `async_shop.apps.management_api` 中，可用内存 repository 和
Temporal fake 在没有 FastAPI 依赖的环境中运行单元测试。

## 文档索引

- `docs/architecture.md`：Temporal 工作流架构设计。
- `docs/testing-strategy.md`：BDD 与 TDD 测试策略。
- `docs/development-plan.md`：后续开发计划。
- `features/order-workflows.feature`：订单典型流程的 BDD 描述。
