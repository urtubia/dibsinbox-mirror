# syntax=docker/dockerfile:1.7
FROM python:3.13-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /app

# ---- builder: resolve runtime deps with uv ----
FROM base AS builder
COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev

# ---- dev: adds dev deps; source is bind-mounted by compose ----
FROM builder AS dev
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen
ENV PATH="/opt/venv/bin:$PATH"
COPY . .
EXPOSE 8000
# Re-sync on start so dependency changes apply without rebuilding the image.
CMD ["sh", "-c", "uv sync --frozen --quiet && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload"]

# ---- runtime: slim production image ----
FROM base AS runtime
RUN useradd --create-home --uid 1000 dibs
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY --chown=dibs:dibs . .
USER dibs
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips=*"]
