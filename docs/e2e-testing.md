# End-to-End Testing

阶段六的最小端到端测试使用 `unittest` 执行，暂不依赖真实 Docker、Temporal 或阶段 3-5 尚未合入的服务实现。

## 当前覆盖

- `features/order-workflows.feature` 中的典型订单流程已经映射到 `tests/e2e/test_order_workflows.py`。
- 测试通过当前已有的 `OrderWorkflow`、`ReturnRefundWorkflow` 和 `ScriptedActivityGateway` 执行。
- 覆盖正常下单完成、支付失败释放库存锁、库存锁定失败不创建支付账单、运输中取消回滚并退款、已完成订单退货退款。
- 额外覆盖支付回调丢失时，通过账单查询兜底完成支付确认。
- `tests/e2e/test_management_api.py` 覆盖管理 API `/health` 的最小集成契约。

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

完整测试发现命令：

```bash
/Users/renziyu/.local/bin/uv run --no-sync python -m unittest discover -s tests
```

只运行端到端测试：

```bash
/Users/renziyu/.local/bin/uv run --no-sync python -m unittest discover -s tests/e2e
```

本地端到端脚本会打印 Docker Compose 级别的建议命令，并运行当前可执行的 e2e unittest：

```bash
scripts/run-e2e-local.sh
```

脚本中的 Docker Compose 命令是阶段六最小版本的本地运行说明；不要求当前环境真实 Docker 可用。
