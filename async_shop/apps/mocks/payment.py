from async_shop.apps.mocks.profile import profile_from_settings, profile_to_dict, replace_profile
from async_shop.config import AppSettings


_profile = profile_from_settings()


def describe_service(settings: AppSettings | None = None) -> dict[str, object]:
    profile = profile_from_settings(settings) if settings is not None else _profile
    return {
        "service": "mock-payment",
        "profile": profile_to_dict(profile),
    }


def get_profile() -> dict[str, int | float]:
    return profile_to_dict(_profile)


def put_profile(values: dict[str, int | float]) -> dict[str, int | float]:
    global _profile
    _profile = replace_profile(values)
    return get_profile()


def main() -> None:
    print("mock-payment service entrypoint")
