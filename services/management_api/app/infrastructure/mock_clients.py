from __future__ import annotations

import asyncio
import json
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from async_shop_shared.config import ServiceUrlSettings


EMPTY_ACTIVITY_LOG = {
    "cancelled_inventory_locks": [],
    "created_payment_bills": [],
    "outbound_orders": [],
    "inbound_orders": [],
    "started_shipments": [],
    "rolled_back_shipments": [],
    "refunded_bills": [],
}


class MockServiceClient(Protocol):
    async def payment_bill_for_order(self, order_id: str) -> dict[str, str] | None:
        ...

    async def activity_log(self, order_id: str) -> dict[str, list[str]]:
        ...


class NullMockServiceClient:
    async def payment_bill_for_order(self, order_id: str) -> dict[str, str] | None:
        return None

    async def activity_log(self, order_id: str) -> dict[str, list[str]]:
        return {key: list(value) for key, value in EMPTY_ACTIVITY_LOG.items()}


class HttpMockServiceClient:
    def __init__(self, settings: ServiceUrlSettings) -> None:
        self._settings = settings

    async def payment_bill_for_order(self, order_id: str) -> dict[str, str] | None:
        try:
            response = await _http_json(
                "GET",
                f"{self._settings.payment_base_url}/orders/{order_id}/bill",
            )
        except RuntimeError:
            return None
        if not response:
            return None
        return {"bill_id": str(response["bill_id"]), "status": str(response["status"])}

    async def activity_log(self, order_id: str) -> dict[str, list[str]]:
        inventory, payment, logistics = await asyncio.gather(
            _safe_activity_log(
                f"{self._settings.inventory_base_url}/__test/orders/{order_id}/activity-log"
            ),
            _safe_activity_log(
                f"{self._settings.payment_base_url}/__test/orders/{order_id}/activity-log"
            ),
            _safe_activity_log(
                f"{self._settings.logistics_base_url}/__test/orders/{order_id}/activity-log"
            ),
        )
        return {
            "cancelled_inventory_locks": inventory["cancelled_inventory_locks"],
            "created_payment_bills": payment["created_payment_bills"],
            "outbound_orders": inventory["outbound_orders"],
            "inbound_orders": inventory["inbound_orders"],
            "started_shipments": logistics["started_shipments"],
            "rolled_back_shipments": logistics["rolled_back_shipments"],
            "refunded_bills": payment["refunded_bills"],
        }


async def _safe_activity_log(url: str) -> dict[str, list[str]]:
    try:
        response = await _http_json("GET", url)
    except RuntimeError:
        return {key: list(value) for key, value in EMPTY_ACTIVITY_LOG.items()}
    return {
        key: [str(item) for item in response.get(key, [])]
        for key in EMPTY_ACTIVITY_LOG
    }


async def _http_json(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return await asyncio.to_thread(_sync_http_json, method, url, payload)


def _sync_http_json(
    method: str,
    url: str,
    payload: dict[str, Any] | None,
) -> dict[str, Any]:
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(
        url,
        data=body,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=5) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{method} {url} failed with HTTP {exc.code}: {detail}") from exc
    except URLError as exc:
        raise RuntimeError(f"{method} {url} failed: {exc}") from exc
