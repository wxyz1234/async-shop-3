# 测试策略

项目采用 BDD 优先、TDD 落地的开发方式。

## BDD 场景

- 正常订单在库存锁定、支付成功、库存出库、物流送达后进入 `COMPLETED`。
- 支付失败时释放库存锁，订单进入 `PAYMENT_FAILED`。
- 库存锁定失败时不创建支付账单、不发起物流，订单进入 `INVENTORY_LOCK_FAILED`。
- 用户在运输中取消时，物流回退、库存入库、支付退款，订单进入 `REFUND_COMPLETED`。
- 已完成订单退货时，走逆向物流、库存入库、支付退款，订单进入 `REFUND_COMPLETED`。

## 当前可执行测试

`tests/workflows/test_order_workflow.py` 使用 `services.workflow_worker.app.application.activities.ScriptedActivityGateway`
覆盖以上场景。`tests/e2e/test_order_workflows.py` 在 e2e 层复用同一套脚本化执行器。

集成测试覆盖：

- `tests/stage3`：管理 API 应用服务、路由契约、内存/数据库 repository 和 Temporal client 适配。
- `tests/stage4`：三个 Mock 的领域服务与 HTTP API 合约。
- `tests/stage5`：Workflow Worker 资源池、Activity registry、HTTP Activity gateway。
- `tests/stage7`：`async_shop_shared.observability` 的日志、健康检查和指标 payload。

真实服务 e2e 位于 `tests/e2e/test_order_workflows_real_services.py`，默认跳过；设置
`ASYNC_SHOP_REAL_E2E=1` 并启动 Docker Compose 服务后才会访问 `http://localhost:8000`。

推荐验证命令：

```bash
/Users/renziyu/.local/bin/uv run pytest
```
