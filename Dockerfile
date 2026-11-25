# Build the web app first; the Python image only gets the finished files, so the server needs no Node.
FROM node:26-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.15-slim

COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --extra garmin --no-install-project

COPY alembic.ini ./
COPY src ./src
RUN uv sync --locked --no-dev --extra garmin

COPY --from=web /web/dist /app/web-dist
ENV HOMESERVER_WEB_DIST=/app/web-dist

RUN useradd --system --create-home --uid 10001 app
USER app

EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn --factory homeserver.main:create_app --host 0.0.0.0 --port 8000"]
