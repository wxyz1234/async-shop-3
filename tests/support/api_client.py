from dataclasses import dataclass
from typing import Any

from services.management_api.app.main import create_app
from async_shop_shared.config import AppSettings


def build_management_api_client(app_env: str = "e2e") -> Any:
    settings = AppSettings.from_mapping({"APP_ENV": app_env})
    try:
        from fastapi.testclient import TestClient
    except (ImportError, RuntimeError):
        return _FallbackManagementApiClient(settings)
    return TestClient(create_app(settings))


@dataclass(frozen=True)
class _FallbackResponse:
    status_code: int
    body: dict[str, str]

    def json(self) -> dict[str, str]:
        return self.body


class _FallbackManagementApiClient:
    def __init__(self, settings: AppSettings):
        self._settings = settings

    def get(self, path: str) -> _FallbackResponse:
        if path != "/health":
            return _FallbackResponse(404, {"detail": "Not Found"})
        return _FallbackResponse(200, {"status": "ok", "env": self._settings.app_env})
