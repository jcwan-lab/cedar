FROM ghcr.io/astral-sh/uv:0.9.17 AS uv
FROM python:3.12-slim
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock alembic.ini ./
RUN uv sync --locked --no-dev --no-install-project
COPY apps/__init__.py apps/__init__.py
COPY apps/api apps/api
COPY apps/mcp apps/mcp
COPY apps/cli apps/cli
COPY packages packages
ENV PATH="/app/.venv/bin:${PATH}" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 65534:65534
EXPOSE 8000
CMD ["uvicorn", "apps.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
