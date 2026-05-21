from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class MetricsSnapshot:
    orders_started: int = 0
    orders_completed: int = 0
    orders_failed: int = 0
    activities_started: int = 0
    activities_failed: int = 0
    open_workflows: int = 0
    queued_activities: int = 0

    @property
    def order_failure_rate(self) -> float:
        if self.orders_started == 0:
            return 0.0
        return round(self.orders_failed / self.orders_started, 4)

    @property
    def activity_failure_rate(self) -> float:
        if self.activities_started == 0:
            return 0.0
        return round(self.activities_failed / self.activities_started, 4)

    def to_dict(self) -> dict[str, int | float]:
        payload: dict[str, int | float] = asdict(self)
        payload["order_failure_rate"] = self.order_failure_rate
        payload["activity_failure_rate"] = self.activity_failure_rate
        return payload
