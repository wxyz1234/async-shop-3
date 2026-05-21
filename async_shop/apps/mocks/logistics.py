from async_shop.config import AppSettings


def describe_service(settings: AppSettings | None = None) -> dict[str, object]:
    settings = settings or AppSettings.from_mapping()
    return {"service": "mock-logistics", "random_delay_ms": settings.mock.random_delay_ms}


def main() -> None:
    print("mock-logistics service entrypoint")
