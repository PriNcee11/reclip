#!/bin/bash
set -e
cd "$(dirname "$0")"

# Check prerequisites
missing=""

if ! command -v uv &> /dev/null; then
    missing="$missing uv"
fi

if ! command -v npm &> /dev/null; then
    missing="$missing npm"
fi

if ! command -v ffmpeg &> /dev/null; then
    missing="$missing ffmpeg"
fi

if [ -n "$missing" ]; then
    echo "Missing required tools:$missing"
    echo ""
    if command -v brew &> /dev/null; then
        echo "Install with:  brew install$missing"
    elif command -v apt &> /dev/null; then
        echo "Install with:  sudo apt install$missing"
    else
        echo "Please install:$missing"
    fi
    exit 1
fi

# Python deps (uv creates .venv from uv.lock) and the page (Astro build)
uv sync --frozen --no-dev -q
if [ ! -d "frontend/dist" ]; then
    echo "Building the page..."
    (cd frontend && npm ci --silent && npm run build --silent)
fi

# Keep yt-dlp fresh — sites (Instagram, Facebook, etc.) break its extractors
# frequently, and the usual fix is simply updating yt-dlp. Skip with RECLIP_NO_UPDATE=1.
if [ -z "$RECLIP_NO_UPDATE" ]; then
    echo "Updating yt-dlp..."
    uv pip install -q -U "yt-dlp[default,curl-cffi,deno]" || echo "  (couldn't update yt-dlp — continuing with the installed version)"
fi

PORT="${PORT:-8899}"
export PORT

echo ""
echo "  ReClip is running at http://localhost:$PORT"
echo ""
uv run --no-sync python app.py
