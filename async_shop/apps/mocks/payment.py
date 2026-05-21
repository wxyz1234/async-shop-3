from async_shop.config import AppSettings


def describe_service(settings: AppSettings | None = None) -> dict[str, object]:
    settings = settings or AppSettings.from_mapping()
    return {
        "service": "mock-payment",
        "callback_drop_rate": settings.mock.payment_callback_drop_rate,
        "callback_duplicate_rate": settings.mock.payment_callback_duplicate_rate,
    }


def main() -> None:
    print("mock-payment service entrypoint")
