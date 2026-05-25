from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum
from typing import Mapping


def build_structured_log_event(
    *,
    event: str,
    order_id: str,
    workflow_id: str,
    run_id: str,
    activity: str,
    state: object,
    message: str | None = None,
    level: str = "INFO",
    extra: Mapping[str, object] | None = None,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "event": event,
        "level": level.upper(),
        "order_id": order_id,
        "workflow_id": workflow_id,
        "run_id": run_id,
        "activity": activity,
        "state": _stringify(state),
        "timestamp": datetime.now(UTC).isoformat(),
    }
    if message is not None:
        payload["message"] = message
    if extra:
        payload.update(extra)
    return payload


def _stringify(value: object) -> str:
    if isinstance(value, Enum):
        return str(value.value)
    return str(value)
