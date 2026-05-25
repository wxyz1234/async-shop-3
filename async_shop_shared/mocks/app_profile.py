from __future__ import annotations

from collections.abc import Mapping

from async_shop_shared.config import AppSettings
from async_shop_shared.mocks.profile import MockProfile


PROFILE_FIELDS = (
    "average_delay_ms",
    "random_delay_ms",
    "failure_rate",
    "timeout_rate",
    "business_failure_rate",
    "payment_callback_drop_rate",
    "payment_callback_duplicate_rate",
)


def profile_from_settings(settings: AppSettings | None = None) -> MockProfile:
    settings = settings or AppSettings.from_mapping()
    return MockProfile(
        average_delay_ms=settings.mock.average_delay_ms,
        random_delay_ms=settings.mock.random_delay_ms,
        failure_rate=settings.mock.failure_rate,
        timeout_rate=settings.mock.timeout_rate,
        payment_callback_drop_rate=settings.mock.payment_callback_drop_rate,
        payment_callback_duplicate_rate=settings.mock.payment_callback_duplicate_rate,
    )


def profile_to_dict(profile: MockProfile) -> dict[str, int | float]:
    return {field_name: getattr(profile, field_name) for field_name in PROFILE_FIELDS}


def replace_profile(values: Mapping[str, int | float]) -> MockProfile:
    profile_values = {field_name: values.get(field_name, 0) for field_name in PROFILE_FIELDS}
    return MockProfile(
        average_delay_ms=int(profile_values["average_delay_ms"]),
        random_delay_ms=int(profile_values["random_delay_ms"]),
        failure_rate=float(profile_values["failure_rate"]),
        timeout_rate=float(profile_values["timeout_rate"]),
        business_failure_rate=float(profile_values["business_failure_rate"]),
        payment_callback_drop_rate=float(profile_values["payment_callback_drop_rate"]),
        payment_callback_duplicate_rate=float(profile_values["payment_callback_duplicate_rate"]),
    )
