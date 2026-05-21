from async_shop.config import AppSettings


def describe_service(settings: AppSettings | None = None) -> dict[str, object]:
    settings = settings or AppSettings.from_mapping()
    return {"service": "mock-inventory", "average_delay_ms": settings.mock.average_delay_ms}


def main() -> None:
    print("mock-inventory service entrypoint")
