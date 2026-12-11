# Build the web app first; the Python image only gets the finished files, so the server needs no Node.
FROM node:26-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# Text-to-speech for the nightly spoken brief (#717): Piper and the MP3 encoder live in their own
# Python 3.12 virtualenv, so they (and their size and GPL licence) stay out of the app. The voice
# is a 63 MB download from Hugging Face. Every step here may fail without breaking the build: the
# app then still starts, and the spoken brief job reports the failure in its source status.
FROM python:3.15-slim AS piper
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
ENV UV_PYTHON_INSTALL_DIR=/opt/python
ARG PIPER_VOICE_URL=https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_GB/alan/medium
RUN mkdir -p /opt/python /opt/piper-voices \
    && ( uv venv --python 3.12 /opt/piper \
         && uv pip install --python /opt/piper/bin/python piper-tts==1.8.0 lameenc==1.9.0 \
       ) || echo "WARNING: piper install failed; the spoken brief will report an error"
RUN python -c "import urllib.request as u; b='${PIPER_VOICE_URL}/en_GB-alan-medium'; \
[u.urlretrieve(b+e, '/opt/piper-voices/en_GB-alan-medium'+e) for e in ('.onnx', '.onnx.json')]" \
    || echo "WARNING: voice download failed; the spoken brief will report an error"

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
COPY data ./data
RUN uv sync --locked --no-dev --extra garmin

COPY --from=piper /opt/python /opt/python
COPY --from=piper /opt/piper /opt/piper
COPY --from=piper /opt/piper-voices /opt/piper-voices

COPY --from=web /web/dist /app/web-dist
ENV HOMESERVER_WEB_DIST=/app/web-dist

RUN useradd --system --create-home --uid 10001 app
USER app

EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn --factory homeserver.main:create_app --host 0.0.0.0 --port 8000"]
