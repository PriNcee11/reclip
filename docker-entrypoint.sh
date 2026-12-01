#!/bin/sh
# Keep yt-dlp fresh on container start — sites (Instagram, Facebook, etc.) break
# its extractors frequently, and the usual fix is simply updating yt-dlp.
# Installs into the app's venv (/app/.venv, owned by the app user) with uv.
# Skip with RECLIP_NO_UPDATE=1.
if [ -z "$RECLIP_NO_UPDATE" ]; then
    echo "Updating yt-dlp (now $(yt-dlp --version 2>/dev/null || echo '?'))..."
    if uv pip install -q -U "yt-dlp[default,curl-cffi,deno]"; then
        echo "  yt-dlp $(yt-dlp --version)"
    else
        echo "  (couldn't update yt-dlp — continuing with the installed version)"
    fi
    rm -rf "${UV_CACHE_DIR:-/tmp/uv-cache}"
fi

exec "$@"
