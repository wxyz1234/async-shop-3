from async_shop.config import AppSettings


def create_app(settings: AppSettings | None = None):
    settings = settings or AppSettings.from_mapping()
    try:
        from fastapi import FastAPI
    except ImportError as exc:
        raise RuntimeError("FastAPI is required to run the management API") from exc

    app = FastAPI(
        title="异步商城管理 API",
        version="0.1.0",
        openapi_url="/openapi.json",
        docs_url="/docs",
        redoc_url="/redoc",
    )

    @app.get("/health")
    async def health():
        return {"status": "ok", "env": settings.app_env}

    return app


def main() -> None:
    try:
        import uvicorn
    except ImportError as exc:
        raise RuntimeError("uvicorn is required to run the management API") from exc

    uvicorn.run("async_shop.apps.management.main:create_app", factory=True, host="0.0.0.0", port=8000)
