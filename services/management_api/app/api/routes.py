from dataclasses import dataclass


@dataclass(frozen=True)
class RouteSpec:
    method: str
    path: str


def route_specs() -> list[RouteSpec]:
    return [
        RouteSpec("POST", "/api/v1/orders"),
        RouteSpec("GET", "/api/v1/orders/{order_id}"),
        RouteSpec("POST", "/api/v1/orders/{order_id}/cancel"),
        RouteSpec("POST", "/api/v1/orders/{order_id}/returns"),
        RouteSpec("POST", "/api/v1/payment-callbacks/mock"),
        RouteSpec("GET", "/internal/orders/{order_id}/workflow-input"),
        RouteSpec("POST", "/internal/orders/{order_id}/states"),
        RouteSpec("POST", "/internal/orders/{order_id}/logistics"),
    ]
