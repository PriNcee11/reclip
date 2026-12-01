"""ReClip: web downloader on top of yt-dlp.

The download logic (yt-dlp, fxtwitter fallback, history, progress) comes first;
the HTTP API (FastAPI) is the last section. The page is an Astro build
(frontend/dist) that FastAPI serves as static files.
"""

import asyncio
import glob
import json
import logging
import os
import re
import subprocess
import tempfile
import threading
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from typing import Annotated, Any
from urllib.parse import parse_qsl, quote, urlencode, urlparse

from fastapi import FastAPI, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.sse import EventSourceResponse, ServerSentEvent
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict
from starlette.exceptions import HTTPException

DOWNLOAD_DIR = os.path.join(os.path.dirname(__file__), "downloads")
os.makedirs(DOWNLOAD_DIR, exist_ok=True)
# Persistent state (download history). Keep it out of DOWNLOAD_DIR: that one gets
# pruned by age, and the history must outlive the files.
DATA_DIR = os.environ.get("RECLIP_DATA_DIR", os.path.join(os.path.dirname(__file__), "data"))

logging.basicConfig(level=logging.INFO, format="[%(asctime)s] [reclip] %(levelname)s %(message)s")
log = logging.getLogger("reclip")

# Public API that mirrors tweets X hides from logged-out clients (sensitive media).
# Used only as a fallback when yt-dlp can't get a video out of an X/Twitter post.
FXTWITTER_API = os.environ.get("RECLIP_FXTWITTER_API", "https://api.fxtwitter.com").rstrip("/")
FXTWITTER_ENABLED = os.environ.get("RECLIP_FXTWITTER", "1") != "0"

# Browser to impersonate (needs curl_cffi) when a site blocks yt-dlp's plain client.
IMPERSONATE_TARGET = os.environ.get("RECLIP_IMPERSONATE", "chrome")
IMPERSONATE_HINTS = ("http error 403", "http error 503", "cloudflare", "impersonat", "captcha")

TWEET_RE = re.compile(
    r"^https?://(?:www\.|mobile\.)?(?:twitter|x|fxtwitter|vxtwitter|fixupx|fixvx)\.com/"
    r"(?:(?P<user>[^/?#]+)/(?:web/)?status|statuses)/(?P<id>\d+)"
    r"(?:/(?:video|photo)/(?P<index>\d+))?",
    re.IGNORECASE,
)

YOUTUBE_RE = re.compile(
    r"^https?://(?:www\.|m\.|music\.)?"
    r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|live/|embed/)|youtu\.be/)"
    r"(?P<id>[\w-]{11})",
    re.IGNORECASE,
)
# Query parameters that only track who shared the link; they don't change the video.
TRACKING_PARAMS = {"si", "s", "t", "feature", "pp", "igsh", "igshid", "fbclid", "gclid",
                   "mibextid", "ref", "ref_src", "is_from_webapp", "sender_device"}
HISTORY_MAX = 5000
# Long HLS videos (1-2 GiB) need far more than a few minutes.
DOWNLOAD_TIMEOUT = int(os.environ.get("RECLIP_DOWNLOAD_TIMEOUT", "3600"))

# Jobs live in memory (lost on restart); the oldest finished ones go past this many.
JOBS_MAX = 200
# Request headers a client (the browser extension) may pass for a captured stream:
# the CDN often wants the player's Referer/Origin. Never cookies: they would carry
# the browser's sessions to the server.
FORWARDED_HEADERS = {"referer": "Referer", "origin": "Origin", "user-agent": "User-Agent"}

jobs = {}
jobs_lock = threading.Lock()
history_lock = threading.Lock()


def parse_ytdlp_json(stdout):
    """Parse yt-dlp JSON output.

    With ``-j`` yt-dlp prints one JSON object per line. Some extractors
    emit multiple videos even with ``--no-playlist``, so stdout contains
    several objects and a plain ``json.loads`` raises "Extra data".
    Return the first valid object.
    """
    for line in stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        return json.loads(line)
    raise ValueError("yt-dlp returned no data")


def error_line(stderr):
    """Most useful line of yt-dlp's stderr: the last ERROR, else the last line."""
    lines = [line.strip() for line in stderr.strip().splitlines() if line.strip()]
    errors = [line for line in lines if line.startswith("ERROR:")]
    if errors:
        return errors[-1]
    return lines[-1] if lines else "yt-dlp failed"


def needs_impersonation(stderr):
    text = stderr.lower()
    return any(hint in text for hint in IMPERSONATE_HINTS)


def run_ytdlp(args, timeout, progress=None):
    """Run yt-dlp; if the site looks like it blocked us, retry once as a real browser.

    With `progress` (a file path), stdout goes there line by line instead of being
    captured, so a watcher can read how far the download is while it runs.
    """
    def run(cmd):
        if not progress:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        with open(progress, "w", encoding="utf-8") as out:
            return subprocess.run(
                [*cmd[:1], *PROGRESS_ARGS, *cmd[1:]],
                stdout=out, stderr=subprocess.PIPE, text=True, timeout=timeout,
            )

    result = run(["yt-dlp", *args])
    if result.returncode != 0 and IMPERSONATE_TARGET and needs_impersonation(result.stderr):
        log.info("retrying with --impersonate %s: %s", IMPERSONATE_TARGET, error_line(result.stderr))
        result = run(["yt-dlp", "--impersonate", IMPERSONATE_TARGET, *args])
    return result


# --- Download progress --------------------------------------------------------

PROGRESS_EVERY = 1.0  # seconds between looks at the progress file

# One line per update: downloaded, total, estimated total, speed, eta, fragment n/of
PROGRESS_ARGS = [
    "--newline", "--progress-template",
    "download:RECLIP %(progress.downloaded_bytes)s %(progress.total_bytes)s "
    "%(progress.total_bytes_estimate)s %(progress.speed)s %(progress.eta)s "
    "%(progress.fragment_index)s %(progress.fragment_count)s",
]


def _num(value):
    try:
        n = float(value)
    except ValueError:
        return None
    return n if n >= 0 else None


def parse_progress(line):
    """{percent, speed, eta} from one of our template lines, or None."""
    parts = line.split()
    if len(parts) != 8 or parts[0] != "RECLIP":
        return None
    done, total, estimate, speed, eta, frag, frags = (_num(v) for v in parts[1:])
    percent = None
    if done is not None and total:
        percent = done / total * 100
    elif frag is not None and frags:
        percent = frag / frags * 100
    elif done is not None and estimate:
        percent = done / estimate * 100
    return {
        "percent": None if percent is None else round(min(percent, 100), 1),
        "speed": speed,
        "eta": None if eta is None else int(eta),
        "bytes": done,
    }


def last_progress(path):
    """The newest progress line of a yt-dlp run (reads only the file's tail)."""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - 4096))
            tail = f.read().decode("utf-8", "replace")
    except OSError:
        return None
    for line in reversed(tail.splitlines()):
        info = parse_progress(line)
        if info:
            return info
    return None


def watch_progress(job, path, stop, every=1.0):
    """Copy the download's progress into the job until `stop` is set.

    yt-dlp downloads video and audio one after the other: `part` counts the
    streams, so the percentage starting over is not mistaken for going backwards.
    """
    last = None
    while not stop.wait(every):
        info = last_progress(path)
        if not info:
            continue
        if last and last["percent"] is not None and info["percent"] is not None \
                and info["percent"] + 20 < last["percent"]:
            job["part"] = job.get("part", 1) + 1
        last = info
        job["progress"] = {**info, "part": job.get("part", 1)}


# --- X/Twitter fallback via fxtwitter -------------------------------------


class FxError(ValueError):
    """The post was found, but it has nothing downloadable at that position."""


def parse_tweet_url(url):
    """Return (user, tweet_id, media_index or None) for an X/Twitter post URL."""
    m = TWEET_RE.match(url.strip())
    if not m:
        return None
    index = int(m.group("index")) if m.group("index") else None
    return (m.group("user") or "i", m.group("id"), index)


def fx_fetch(user, tweet_id):
    api_url = f"{FXTWITTER_API}/{quote(user, safe='')}/status/{tweet_id}"
    req = urllib.request.Request(api_url, headers={"User-Agent": "reclip"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as e:
        try:
            message = json.load(e).get("message")
        except Exception:
            message = None
        raise ValueError(f"fxtwitter: {message or e}") from e
    tweet = data.get("tweet")
    if not tweet:
        raise ValueError(f"fxtwitter: {data.get('message') or 'no tweet in response'}")
    return tweet


def fx_media(tweet):
    """All media of the post, in X's order (the N in /video/N counts photos too).

    Like yt-dlp, fall back to the quoted post when the post itself has none.
    """
    media = (tweet.get("media") or {}).get("all") or []
    if not media:
        media = ((tweet.get("quote") or {}).get("media") or {}).get("all") or []
    return media


def is_video(media):
    return media.get("type") in ("video", "gif")


def is_twimg(url):
    return urlparse(url).hostname == "video.twimg.com"


def fx_variants(media):
    """Progressive MP4s of one video, best first, one per height."""
    variants = []
    for f in media.get("formats") or media.get("variants") or []:
        url = f.get("url") or ""
        if "mp4" not in (f.get("container") or f.get("content_type") or ""):
            continue
        if not is_twimg(url):
            continue
        size = re.search(r"/(\d+)x(\d+)/", url)
        height = int(size.group(2)) if size else None
        variants.append({"url": url, "height": height, "bitrate": f.get("bitrate") or 0})
    if not variants and is_twimg(media.get("url") or ""):
        variants.append({"url": media["url"], "height": media.get("height"), "bitrate": 0})

    variants.sort(key=lambda v: (v["height"] or 0, v["bitrate"]), reverse=True)
    best = {}
    for v in variants:
        best.setdefault(v["height"], v)
    return list(best.values())


def fx_select(url):
    """Resolve an X post URL to (tweet, media, variants) through fxtwitter."""
    user, tweet_id, index = parse_tweet_url(url)
    tweet = fx_fetch(user, tweet_id)
    media = fx_media(tweet)
    if index is None:
        videos = [m for m in media if is_video(m)]
        if not videos:
            raise FxError("This post has no video (only images or text)")
        selected = videos[0]
    else:
        if index < 1 or index > len(media):
            raise FxError(f"Media #{index} not found in this post")
        selected = media[index - 1]
        if not is_video(selected):
            raise FxError(f"Media #{index} is not a video")
    variants = fx_variants(selected)
    if not variants:
        raise FxError("No downloadable video found in this post")
    return tweet, selected, variants


def fx_info(url):
    tweet, media, variants = fx_select(url)
    author = tweet.get("author") or {}
    formats = []
    for v in variants:
        if v["height"]:
            formats.append({"id": f"fx-{v['height']}", "label": f"{v['height']}p", "height": v["height"]})
    return {
        "title": (tweet.get("text") or "").strip() or f"Post {tweet.get('id', '')}".strip(),
        "thumbnail": media.get("thumbnail_url") or "",
        "duration": media.get("duration"),
        "uploader": author.get("name") or author.get("screen_name") or "",
        "formats": formats,
        "source": "fxtwitter",
    }


def fx_direct_url(url, format_id):
    """Direct video.twimg.com MP4 for a post, at the height in ``fx-<height>`` if present."""
    _, _, variants = fx_select(url)
    if format_id and format_id.startswith("fx-"):
        wanted = format_id[3:]
        for v in variants:
            if str(v["height"]) == wanted:
                return v["url"]
    return variants[0]["url"]


def fallback_allowed(url):
    return FXTWITTER_ENABLED and parse_tweet_url(url) is not None


# --- Download history -------------------------------------------------------


def history_key(url):
    """Same key for the different spellings of one video's link."""
    url = url.strip()
    ref = parse_tweet_url(url)
    if ref:
        return f"x:{ref[1]}" + (f"/{ref[2]}" if ref[2] else "")
    m = YOUTUBE_RE.match(url)
    if m:
        return f"youtube:{m.group('id')}"
    p = urlparse(url)
    host = (p.hostname or "").removeprefix("www.")
    query = sorted(
        (k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS
    )
    key = host + p.path.rstrip("/")
    return f"{key}?{urlencode(query)}" if query else key


def history_path():
    return os.path.join(DATA_DIR, "history.json")


def load_history():
    try:
        with open(history_path(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        log.warning("could not read history: %s", e)
        return {}


def history_lookup(url):
    """When (and how) this link was downloaded before, or None."""
    with history_lock:
        return load_history().get(history_key(url))


def history_meta(data):
    """Card details worth keeping with a history entry (only well-formed ones)."""
    meta = {}
    thumbnail = data.get("thumbnail")
    if isinstance(thumbnail, str) and urlparse(thumbnail).scheme in ("http", "https"):
        meta["thumbnail"] = thumbnail[:1000]
    uploader = data.get("uploader")
    if isinstance(uploader, str) and uploader.strip():
        meta["uploader"] = uploader.strip()[:200]
    duration = data.get("duration")
    if isinstance(duration, (int, float)) and not isinstance(duration, bool) and duration > 0:
        meta["duration"] = duration
    page = data.get("page")
    if isinstance(page, str) and len(page) <= 2000 and urlparse(page).scheme in ("http", "https"):
        meta["page"] = page
    return meta


def seen_before(urls):
    """The first of these links (video or page) that is downloading or was downloaded.

    Cheap (no yt-dlp): the extension asks on every page it opens.
    """
    keys = {history_key(u) for u in urls}
    if not keys:
        return None

    def matches(item):
        return any(
            isinstance(item.get(f), str) and history_key(item[f]) in keys
            for f in ("url", "page")
        )

    with jobs_lock:
        for job_id, job in reversed(list(jobs.items())):
            if job["status"] == "downloading" and matches({"url": job["url"], **job.get("meta", {})}):
                return {**job_view(job_id, job), "status": "downloading"}
    with history_lock:
        history = load_history()
    for key in keys:
        if key in history:
            return {**history[key], "status": "done"}
    for entry in reversed(list(history.values())):
        if matches(entry):
            return {**entry, "status": "done"}
    return None


def history_record(url, title, format_choice, meta=None):
    entry = {
        "url": url,
        "title": title,
        "format": format_choice,
        "at": now_iso(),
        **(meta or {}),
    }
    key = history_key(url)
    with history_lock:
        history = load_history()
        history.pop(key, None)  # re-insert so the oldest entries go first
        history[key] = entry
        while len(history) > HISTORY_MAX:
            history.pop(next(iter(history)))
        tmp = history_path() + ".tmp"
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(history, f, ensure_ascii=False)
            os.replace(tmp, history_path())
        except OSError as e:
            log.warning("could not save history: %s", e)


# --- Downloads -------------------------------------------------------------


def clean_headers(raw):
    """Only the forwardable headers, well-formed; anything else is dropped silently."""
    headers = {}
    if not isinstance(raw, dict):
        return headers
    for key, value in raw.items():
        name = FORWARDED_HEADERS.get(str(key).lower())
        if not name or not isinstance(value, str):
            continue
        value = value.strip()
        if not value or len(value) > 1000 or any(c in value for c in "\r\n\0"):
            continue
        if name in ("Referer", "Origin") and urlparse(value).scheme not in ("http", "https"):
            continue
        headers[name] = value
    return headers


def header_args(headers):
    args = []
    for name, value in (headers or {}).items():
        args += ["--add-header", f"{name}:{value}"]
    return args


def download_args(url, out_template, format_choice, format_id, headers=None):
    args = ["--no-playlist", *header_args(headers), "-o", out_template]
    if format_choice == "audio":
        args += ["-x", "--audio-format", "mp3"]
    elif format_id:
        # Middle option: a format that already has audio (HLS sites) when there is no
        # separate audio to merge; otherwise "/best" would ignore the chosen quality.
        args += ["-f", f"{format_id}+bestaudio/{format_id}/best", "--merge-output-format", "mp4"]
    else:
        args += ["-f", "bestvideo+bestaudio/best", "--merge-output-format", "mp4"]
    args.append(url)
    return args


def run_download(job_id, url, format_choice, format_id):
    job = jobs[job_id]
    out_template = os.path.join(DOWNLOAD_DIR, f"{job_id}.%(ext)s")
    try:
        _download(job, job_id, url, out_template, format_choice, format_id)
    finally:
        job["finished"] = now_iso()


def now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def run_watched(job, job_id, args):
    """run_ytdlp for a download, keeping job["progress"] current while it runs."""
    path = os.path.join(tempfile.gettempdir(), f"reclip-{job_id}.progress")
    stop = threading.Event()
    watcher = threading.Thread(target=watch_progress, args=(job, path, stop, PROGRESS_EVERY), daemon=True)
    watcher.start()
    try:
        return run_ytdlp(args, timeout=DOWNLOAD_TIMEOUT, progress=path)
    finally:
        stop.set()
        watcher.join(timeout=5)
        job.pop("part", None)
        try:
            os.remove(path)
        except OSError:
            pass


def _download(job, job_id, url, out_template, format_choice, format_id):
    try:
        via_fx = bool(format_id and format_id.startswith("fx-"))
        if not via_fx:
            args = download_args(url, out_template, format_choice, format_id, job.get("headers"))
            result = run_watched(job, job_id, args)
            if result.returncode != 0:
                error = error_line(result.stderr)
                log.warning("download failed url=%s: %s", url, error)
                if not fallback_allowed(url):
                    job["status"] = "error"
                    job["error"] = error
                    return
                via_fx = True

        if via_fx:
            try:
                direct = fx_direct_url(url, format_id)
            except Exception as e:
                log.warning("fxtwitter fallback failed url=%s: %s", url, e)
                job["status"] = "error"
                job["error"] = str(e)
                return
            log.info("downloading via fxtwitter url=%s", url)
            # A single progressive MP4 with audio: "bestvideo+bestaudio/best" just picks it.
            result = run_watched(job, job_id, download_args(direct, out_template, format_choice, None))
            if result.returncode != 0:
                job["status"] = "error"
                job["error"] = error_line(result.stderr)
                log.warning("download failed url=%s: %s", direct, job["error"])
                return

        files = glob.glob(os.path.join(DOWNLOAD_DIR, f"{job_id}.*"))
        if not files:
            job["status"] = "error"
            job["error"] = "Download completed but no file was found"
            return

        if format_choice == "audio":
            target = [f for f in files if f.endswith(".mp3")]
            chosen = target[0] if target else files[0]
        else:
            target = [f for f in files if f.endswith(".mp4")]
            chosen = target[0] if target else files[0]

        for f in files:
            if f != chosen:
                try:
                    os.remove(f)
                except OSError:
                    pass

        job["status"] = "done"
        job["file"] = chosen
        ext = os.path.splitext(chosen)[1]
        title = job.get("title", "").strip()
        # Sanitize title for filename
        if title:
            safe_title = "".join(c for c in title if c not in '\\/:*?"<>|\n\r\t').strip()[:100].strip()
            job["filename"] = f"{safe_title}{ext}" if safe_title else os.path.basename(chosen)
        else:
            job["filename"] = os.path.basename(chosen)
        history_record(url, title, format_choice, job.get("meta"))
    except subprocess.TimeoutExpired:
        job["status"] = "error"
        job["error"] = f"Download timed out ({DOWNLOAD_TIMEOUT // 60} min limit)"
    except Exception as e:
        job["status"] = "error"
        job["error"] = str(e)


# --- HTTP API (FastAPI) --------------------------------------------------------
#
# Contract kept from the Flask version, because the browser extension depends on it:
# same paths, same JSON fields, and errors as {"error": "..."} with status 400/404.
#
# Endpoints are plain `def`: FastAPI runs them in a thread pool, which suits code
# that blocks (yt-dlp subprocesses, urllib, file I/O). Only the SSE stream is
# `async def`, and it never blocks: it only reads the in-memory job list.
#
# Jobs live in this process's memory, so run ONE worker (uvicorn --workers 1).

app = FastAPI(
    title="ReClip",
    summary="Video and audio downloader on top of yt-dlp",
    version="2.0.0",
)


class ErrorOut(BaseModel):
    error: str


ERRORS = {400: {"model": ErrorOut}}


@app.exception_handler(HTTPException)
def http_error(request, exc):
    """FastAPI answers {"detail": ...}; the extension reads {"error": ...}."""
    return JSONResponse({"error": str(exc.detail)}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
def validation_error(request, exc):
    """A body or query that does not fit the models: 400 + readable message (not 422)."""
    problems = []
    for err in exc.errors():
        where = ".".join(str(p) for p in err["loc"][1:])
        problems.append(f"{where}: {err['msg']}" if where else err["msg"])
    return JSONResponse({"error": "; ".join(problems) or "Invalid request"}, status_code=400)


def fail(message, status=400):
    raise HTTPException(status_code=status, detail=message)


# Request bodies are tolerant on purpose: clients (the extension, old pages) may
# send extra or odd fields. Unknown fields are kept (extra="allow") and the
# cleaning helpers (clean_headers, history_meta) drop bad values silently instead
# of rejecting the whole request. Strict types go on the responses.
class Loose(BaseModel):
    model_config = ConfigDict(extra="allow")


class UrlIn(Loose):
    url: str = ""


class InfoIn(UrlIn):
    headers: Any = None


class DownloadIn(UrlIn):
    format: str = "video"
    format_id: str | None = None
    title: str | None = ""
    headers: Any = None
    source: Any = None
    # thumbnail, uploader, duration, page: extra fields, checked by history_meta()


class LookupIn(BaseModel):
    urls: list[Any]


class Format(BaseModel):
    id: str
    label: str
    height: int | float


class InfoOut(BaseModel):
    title: str | None = ""
    thumbnail: str | None = ""
    duration: int | float | None = None
    uploader: str | None = ""
    formats: list[Format] = []
    downloaded: dict[str, Any] | None = None
    source: str | None = None


class UrlsOut(BaseModel):
    urls: list[str]


class HistoryOut(BaseModel):
    entries: list[dict[str, Any]]
    total: int


class LookupOut(BaseModel):
    match: dict[str, Any] | None


class JobOut(BaseModel):
    job_id: str


class Progress(BaseModel):
    percent: float | None = None
    speed: float | None = None
    eta: int | None = None
    bytes: float | None = None
    part: int = 1


class JobView(BaseModel):
    # Card details (thumbnail, uploader, duration, page) come along as extra fields.
    model_config = ConfigDict(extra="allow")

    id: str
    status: str
    url: str
    title: str | None = ""
    format: str = "video"
    headers: dict[str, str] = {}
    source: str = "web"
    created: str | None = None
    finished: str | None = None
    filename: str | None = None
    error: str | None = None
    progress: Progress | None = None


class JobsOut(BaseModel):
    jobs: list[JobView]


class StatusOut(BaseModel):
    status: str
    error: str | None = None
    filename: str | None = None
    progress: Progress | None = None


def required_url(body):
    url = body.url.strip()
    if not url:
        fail("No URL provided")
    return url


@app.post("/api/info", response_model=InfoOut, response_model_exclude_unset=True, responses=ERRORS)
def get_info(body: InfoIn):
    """Title, thumbnail and qualities of a link, and whether it was downloaded before."""
    url = required_url(body)
    headers = clean_headers(body.headers)
    try:
        result = run_ytdlp(["--no-playlist", *header_args(headers), "-j", url], timeout=60)
    except subprocess.TimeoutExpired:
        fail("Timed out fetching video info")
    if result.returncode != 0:
        error = error_line(result.stderr)
        log.warning("info failed url=%s: %s", url, error)
        if fallback_allowed(url):
            try:
                info = fx_info(url)
                log.info("info via fxtwitter url=%s", url)
                return {**info, "downloaded": history_lookup(url)}
            except FxError as e:
                error = str(e)
            except Exception as e:
                log.warning("fxtwitter fallback failed url=%s: %s", url, e)
        fail(error)

    try:
        info = parse_ytdlp_json(result.stdout)
    except ValueError as e:
        fail(str(e))

    # Quality options: the best format per resolution
    best_by_height = {}
    for f in info.get("formats") or []:
        height = f.get("height")
        if height and f.get("vcodec", "none") != "none":
            tbr = f.get("tbr") or 0
            if height not in best_by_height or tbr > (best_by_height[height].get("tbr") or 0):
                best_by_height[height] = f
    formats = [{"id": f["format_id"], "label": f"{h}p", "height": h} for h, f in best_by_height.items()]
    formats.sort(key=lambda x: x["height"], reverse=True)

    return {
        "title": info.get("title", ""),
        "thumbnail": info.get("thumbnail", ""),
        "duration": info.get("duration"),
        "uploader": info.get("uploader", ""),
        "formats": formats,
        "downloaded": history_lookup(url),
    }


@app.post("/api/expand", response_model=UrlsOut, responses=ERRORS)
def expand_url(body: UrlIn):
    """Split an X post with several videos into one URL per video (/video/N).

    Anything else, or any failure, comes back unchanged as a single URL.
    """
    url = required_url(body)
    ref = parse_tweet_url(url)
    if not FXTWITTER_ENABLED or not ref or ref[2] is not None:
        return {"urls": [url]}
    try:
        tweet = fx_fetch(ref[0], ref[1])
    except Exception as e:
        log.info("expand skipped url=%s: %s", url, e)
        return {"urls": [url]}

    positions = [n for n, m in enumerate(fx_media(tweet), 1) if is_video(m)]
    if len(positions) <= 1:
        return {"urls": [url]}
    user = (tweet.get("author") or {}).get("screen_name") or ref[0]
    base = f"https://x.com/{user}/status/{ref[1]}"
    return {"urls": [f"{base}/video/{n}" for n in positions]}


@app.post("/api/playlist", response_model=UrlsOut, responses=ERRORS)
def get_playlist_info(body: UrlIn):
    """The video URLs of a playlist."""
    url = required_url(body)
    try:
        result = subprocess.run(["yt-dlp", "--flat-playlist", "-J", url], capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        fail("Timed out fetching playlist info")
    if result.returncode != 0:
        fail(error_line(result.stderr))
    try:
        entries = json.loads(result.stdout).get("entries") or []
    except ValueError as e:
        fail(str(e))
    return {"urls": [e["url"] for e in entries if isinstance(e.get("url"), str)]}


@app.get("/api/history", response_model=HistoryOut, responses=ERRORS)
def get_history(limit: int = 50, offset: int = 0):
    """Past downloads, newest first, a page at a time."""
    limit = max(1, min(limit, 500))
    offset = max(0, offset)
    with history_lock:
        entries = list(load_history().values())
    entries.reverse()
    return {"entries": entries[offset:offset + limit], "total": len(entries)}


@app.post("/api/lookup", response_model=LookupOut, responses=ERRORS)
def lookup(body: LookupIn):
    """Has any of these links (a page and its videos) been downloaded, or is it downloading?

    Cheap (no yt-dlp): the extension asks on every page it opens.
    """
    urls = [u.strip() for u in body.urls[:50] if isinstance(u, str) and u.strip() and len(u) <= 4000]
    return {"match": seen_before(urls)}


@app.post("/api/download", response_model=JobOut, responses=ERRORS)
def start_download(body: DownloadIn):
    """Start a download in the background; follow it with /api/status, /api/jobs or the SSE stream."""
    url = required_url(body)
    data = body.model_dump()  # includes the extra card fields
    job_id = uuid.uuid4().hex[:10]
    with jobs_lock:
        jobs[job_id] = {
            "status": "downloading", "url": url, "title": body.title or "", "meta": history_meta(data),
            "format": "audio" if body.format == "audio" else "video",
            "headers": clean_headers(body.headers),
            "source": str(body.source or "web")[:20],
            "created": now_iso(),
        }
        prune_jobs()

    # A thread, not asyncio: the download is a blocking yt-dlp run of up to an hour.
    thread = threading.Thread(target=run_download, args=(job_id, url, body.format, body.format_id))
    thread.daemon = True
    thread.start()
    return {"job_id": job_id}


def prune_jobs():
    """Forget the oldest finished jobs past JOBS_MAX (call with jobs_lock held)."""
    finished = [k for k, j in jobs.items() if j["status"] != "downloading"]
    for key in finished[:max(0, len(jobs) - JOBS_MAX)]:
        del jobs[key]


def job_view(job_id, job):
    return {
        "id": job_id,
        "status": job["status"],
        "url": job["url"],
        "title": job.get("title", ""),
        "format": job.get("format", "video"),
        "headers": job.get("headers") or {},
        "source": job.get("source", "web"),
        "created": job.get("created"),
        "finished": job.get("finished"),
        "filename": job.get("filename"),
        "error": job.get("error"),
        "progress": job.get("progress") if job["status"] == "downloading" else None,
        **(job.get("meta") or {}),
    }


def jobs_snapshot(limit=50):
    with jobs_lock:
        items = [job_view(k, j) for k, j in jobs.items()]
    items.reverse()
    return items[:limit]


@app.get("/api/jobs", response_model=JobsOut, responses=ERRORS)
def list_jobs(limit: int = 50):
    """This server's downloads (in progress and recent), newest first."""
    return {"jobs": jobs_snapshot(max(1, min(limit, JOBS_MAX)))}


# How often the stream looks at the job list, and how long it may stay silent
# before sending a keep-alive comment (so proxies do not cut the connection).
EVENTS_EVERY = 0.5
EVENTS_KEEPALIVE = 15.0


@app.get("/api/jobs/events", response_class=EventSourceResponse)
async def job_events(limit: Annotated[int, Query(ge=1, le=200)] = 50):
    """Live job list (Server-Sent Events): one `jobs` event every time it changes.

    Replaces polling /api/status and /api/jobs in the page. Those stay for the
    extension. `async def` + `await asyncio.sleep`: waiting never holds a thread.
    """
    last, quiet = None, 0.0
    while True:
        snapshot = jobs_snapshot(limit)
        if snapshot != last:
            last, quiet = snapshot, 0.0
            yield ServerSentEvent(event="jobs", data={"jobs": snapshot})
        elif quiet >= EVENTS_KEEPALIVE:
            quiet = 0.0
            yield ServerSentEvent(comment="keep-alive")
        await asyncio.sleep(EVENTS_EVERY)
        quiet += EVENTS_EVERY


@app.get("/api/status/{job_id}", response_model=StatusOut, responses={404: {"model": ErrorOut}})
def check_status(job_id: str):
    job = jobs.get(job_id)
    if not job:
        fail("Job not found", 404)
    return {
        "status": job["status"],
        "error": job.get("error"),
        "filename": job.get("filename"),
        "progress": job.get("progress") if job["status"] == "downloading" else None,
    }


@app.get("/api/file/{job_id}", response_class=FileResponse, responses={404: {"model": ErrorOut}})
def download_file(job_id: str):
    job = jobs.get(job_id)
    if not job or job["status"] != "done":
        fail("File not ready", 404)
    return FileResponse(job["file"], filename=job["filename"])


# The page: the Astro build, served as static files (index.html at /).
# Mounted last so it never shadows /api. Missing in tests and before `npm run build`.
FRONTEND_DIR = os.environ.get("RECLIP_FRONTEND_DIR", os.path.join(os.path.dirname(__file__), "frontend", "dist"))
if os.path.isdir(FRONTEND_DIR):
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
else:
    log.warning("no frontend build at %s: only the API is served", FRONTEND_DIR)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", 8899)))
