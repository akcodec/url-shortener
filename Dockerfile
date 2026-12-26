FROM ghcr.io/astral-sh/uv:0.14.0 AS uv
FROM python:3.13-slim

COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never

COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project

COPY src ./src
COPY alembic.ini ./
COPY migrations ./migrations
RUN uv sync --locked --no-dev

EXPOSE 8000
CMD ["/app/.venv/bin/uvicorn", "url_shortener.api:app", "--host", "0.0.0.0", "--port", "8000"]
