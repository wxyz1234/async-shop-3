FROM python:3.14-slim

ENV PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    PATH="/root/.local/bin:${PATH}"

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && curl -LsSf https://astral.sh/uv/install.sh | sh

COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev

COPY services ./services
COPY async_shop_shared ./async_shop_shared
COPY migrations ./migrations

EXPOSE 8004
CMD ["uv", "run", "--no-sync", "async-shop-worker"]
