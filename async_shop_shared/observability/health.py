from __future__ import annotations

from datetime import UTC, datetime
from typing import Mapping

from async_shop_shared.observability.metrics import MetricsSnapshot


def build_health_payload(
    *,
    service: str,
    environment: str,
    checks: Mapping[str, bool] | None = None,
    metrics: MetricsSnapshot | None = None,
) -> dict[str, object]:
    checks = checks or {}
    check_statuses = {name: "ok" if healthy else "failed" for name, healthy in checks.items()}
    status = "ok" if all(checks.values()) else "degraded"
    if not checks:
        status = "ok"

    return {
        "status": status,
        "service": service,
        "environment": environment,
        "generated_at": datetime.now(UTC).isoformat(),
        "checks": check_statuses,
        "metrics": (metrics or MetricsSnapshot()).to_dict(),
    }
