# 测试策略

项目采用 BDD 优先、TDD 落地的开发方式。

## BDD 场景

- 正常订单在库存锁定、支付成功、库存出库、物流送达后进入 `COMPLETED`。
- 支付失败时释放库存锁，订单进入 `PAYMENT_FAILED`。
- 库存锁定失败时不创建支付账单、不发起物流，订单进入 `INVENTORY_LOCK_FAILED`。
- 用户在运输中取消时，物流回退、库存入库、支付退款，订单进入 `REFUND_COMPLETED`。
- 已完成订单退货时，走逆向物流、库存入库、支付退款，订单进入 `REFUND_COMPLETED`。

## 当前可执行测试

`tests/workflows/test_order_workflow.py` 使用脚本化 Activity Gateway 覆盖以上场景。
这些测试兼容 pytest；在 uv 或 pytest 尚未安装的初始环境中，也可以使用 Python 标准库
`unittest` 运行。
