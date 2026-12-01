# 1) The page: Astro builds static files (frontend/dist).
FROM node:24-slim AS frontend
WORKDIR /src
ENV ASTRO_TELEMETRY_DISABLED=1
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# 2) The app: FastAPI + yt-dlp + ffmpeg, serving that page.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

RUN apt-get update && \
    apt-get install -y --no-install-recommends ffmpeg && \
    rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /usr/local/bin/uv

WORKDIR /app

# Dependencies first (cached while uv.lock doesn't change), then the code.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY app.py docker-entrypoint.sh ./
COPY ytdlp-plugins ./ytdlp-plugins
COPY --from=frontend /src/dist ./frontend/dist

# The venv belongs to the app user so the entrypoint can update yt-dlp in it.
RUN useradd -m -u 1000 reclip && \
    mkdir -p /app/downloads /app/data && \
    chown -R reclip:reclip /app
USER reclip

# PYTHONPATH: our yt-dlp plugins (yt_dlp_plugins namespace), loaded by every yt-dlp run.
ENV VIRTUAL_ENV=/app/.venv \
    PATH=/app/.venv/bin:$PATH \
    UV_CACHE_DIR=/tmp/uv-cache \
    PYTHONPATH=/app/ytdlp-plugins

EXPOSE 8899

ENTRYPOINT ["sh", "/app/docker-entrypoint.sh"]
# ONE worker: the job list lives in this process's memory.
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8899", "--workers", "1", "--timeout-graceful-shutdown", "5"]
