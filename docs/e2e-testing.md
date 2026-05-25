# End-to-End Testing

当前端到端测试分为两层：默认可执行的内存工作流/API 健康检查测试，以及需要本地 Docker 服务的真实服务测试。

## 当前覆盖

- `features/order-workflows.feature` 中的典型订单流程已经映射到 `tests/e2e/test_order_workflows.py`。
- 默认测试通过 `services.workflow_worker.app.domain.workflows` 中的 `OrderWorkflow`、
  `ReturnRefundWorkflow` 和 `ScriptedActivityGateway` 执行，不依赖 Docker 或 Temporal 进程。
- 覆盖正常下单完成、支付失败释放库存锁、库存锁定失败不创建支付账单、运输中取消回滚并退款、已完成订单退货退款。
- 额外覆盖支付回调丢失时，通过账单查询兜底完成支付确认。
- `tests/e2e/test_management_api.py` 覆盖管理 API `/health` 的最小集成契约。
- `tests/e2e/test_order_workflows_real_services.py` 覆盖真实服务链路；默认跳过，只有设置
  `ASYNC_SHOP_REAL_E2E=1` 且本地服务可访问时才运行。

## 服务化测试约束

端到端和集成测试必须引用新的服务包与共享包：

- 管理 API：`services.management_api.app`
- Worker：`services.workflow_worker.app`
- 库存 Mock：`services.inventory_mock.app`
- 支付 Mock：`services.payment_mock.app`
- 物流 Mock：`services.logistics_mock.app`
- 共享契约：`async_shop_shared`

测试不再引用 `async_shop.apps.*`、`async_shop.mocks.*`、`async_shop.workflows.*`、
`async_shop.worker.*` 或 `servers/*`。真实服务 e2e 使用 Compose 服务名
`management-api`、`workflow-worker`、`inventory-mock`、`payment-mock`、`logistics-mock`。

## 运行命令

完整 pytest 命令：

```bash
/Users/renziyu/.local/bin/uv run pytest
```

只运行端到端测试：

```bash
/Users/renziyu/.local/bin/uv run pytest tests/e2e
```

运行真实服务 e2e 前先启动 Compose 服务：

```bash
docker compose up -d --build postgres temporal temporal-ui management-api workflow-worker inventory-mock payment-mock logistics-mock
ASYNC_SHOP_REAL_E2E=1 /Users/renziyu/.local/bin/uv run pytest tests/e2e/test_order_workflows_real_services.py
```

真实服务测试默认访问 `http://localhost:8000`；可以用 `ASYNC_SHOP_E2E_BASE_URL` 覆盖管理 API 地址。
