# 异步商城 Temporal 工作流架构

## 概要

Temporal 负责订单状态流转。FastAPI 负责创建订单、接收回调、查询状态；
Worker 执行 Activity，并与 PostgreSQL、库存 Mock、支付 Mock、物流 Mock 交互。

当前第一版实现包含两个工作流：

- `OrderWorkflow`：正常下单履约、支付失败、库存失败、运输中取消。
- `ReturnRefundWorkflow`：完成订单后的退货、逆向物流、库存入库、支付退款。

## 服务边界

运行时服务采用 `services/` 下的 5 个独立服务目录：

- `services/management_api`：管理 API，负责 HTTP 请求模型、路由、订单应用服务、
  repository 适配和 Temporal client 适配。
- `services/workflow_worker`：Temporal Worker，负责工作流注册、Activity 注册、
  Worker 资源池、健康检查和 Activity 对外部服务的 HTTP 适配。
- `services/inventory_mock`：库存 Mock 服务，负责库存领域模型、HTTP API 和故障注入 profile。
- `services/payment_mock`：支付 Mock 服务，负责账单、支付状态、退款和回调故障注入。
- `services/logistics_mock`：物流 Mock 服务，负责正向、回滚、逆向物流事件。

每个服务目录都包含 `app/main.py`、`app/api/`、`app/domain/`、`app/application/`、
`app/infrastructure/`、`app/config.py` 和服务自己的 `Dockerfile`。服务内部可以按自身需要
继续拆分模块，但跨服务共享能力只能放入 `async_shop_shared/`。

`async_shop_shared/` 只承载共享契约和基础能力，例如配置对象、订单状态枚举、数据库 schema、
订单状态持久化辅助、可观测性 helper。具体 HTTP 路由、mock 业务规则、工作流注册和服务启动逻辑
归属各自服务，不再放在 `async_shop.apps.*`。

Docker Compose 使用领域化服务名：`management-api`、`workflow-worker`、`inventory-mock`、
`payment-mock`、`logistics-mock`。容器内部调用使用这些服务名，例如
`http://inventory-mock:8001`、`http://payment-mock:8002`、`http://logistics-mock:8003`。

## OrderWorkflow

```mermaid
flowchart TD
    A["用户下单"] --> B["CREATED"]
    B --> C["锁定库存 Activity"]
    C -->|失败| C1["INVENTORY_LOCK_FAILED"]
    C -->|成功| D["INVENTORY_LOCKED"]
    D --> E["创建支付账单 Activity"]
    E --> F["PAYMENT_PENDING"]
    F --> G{"支付确认"}
    G -->|支付回调 Signal 成功| H["PAID"]
    G -->|查询支付账单成功| H
    G -->|失败或超时| G1["取消库存锁 Activity"]
    G1 --> G2["PAYMENT_FAILED"]
    H --> I["库存出库 Activity"]
    I --> J["STOCK_OUTBOUND"]
    J --> K["发起正向物流 Activity"]
    K --> L["SHIPPING"]
    L --> M{"物流过程"}
    M -->|路径更新| L
    M -->|用户取消 Signal| N["CANCEL_REQUESTED"]
    M -->|用户收货| O["DELIVERED"]
    N --> P["LOGISTICS_ROLLING_BACK"]
    P --> Q["物流回退 Activity"]
    Q --> R["RETURNED_TO_WAREHOUSE"]
    R --> S["库存入库 Activity"]
    S --> T["STOCK_INBOUND"]
    T --> U["REFUNDING"]
    U --> V["支付退款 Activity"]
    V --> W["REFUND_COMPLETED"]
    O --> X["COMPLETED"]
```

## ReturnRefundWorkflow

```mermaid
flowchart TD
    A["完成订单后用户申请退货"] --> B["RETURN_REQUESTED"]
    B --> C["发起逆向物流 Activity"]
    C --> D["RETURN_SHIPPING"]
    D --> E{"退货物流过程"}
    E -->|路径更新| D
    E -->|货物回仓| F["RETURN_DELIVERED"]
    F --> G["库存入库 Activity"]
    G --> H["STOCK_INBOUND"]
    H --> I["REFUNDING"]
    I --> J["支付退款 Activity"]
    J --> K["REFUND_COMPLETED"]
```

## Signal 与 Query

- `OrderWorkflow.payment_callback_received(status)`：不可靠支付回调入口。
- `OrderWorkflow.cancel_requested()`：订单运输中用户取消入口。
- `OrderWorkflow.logistics_event_received(event_type)`：物流事件 Signal 入口；当前 HTTP Activity 链路主要通过
  `logistics-mock` 的 `next-event` 接口主动拉取物流事件。
- `ReturnRefundWorkflow.logistics_event_received(event_type)`：逆向物流事件。
- `current_order_state()`：查询两个工作流的最新订单状态。

## Activity 边界

Activity 专门包裹副作用，Workflow 只做编排：

- 订单状态持久化。
- 库存锁定、取消库存锁、库存出库、库存入库。
- 支付账单创建、支付账单查询、支付退款。
- 物流单创建、物流路径事件、物流回退。

由于 Temporal 可能重试 Activity，所有 Activity 都必须按幂等方式实现。
