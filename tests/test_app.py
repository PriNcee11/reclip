import json
import os
import subprocess
import threading
import time
import types

import pytest
from fastapi.testclient import TestClient

import app as reclip

VID = "https://video.twimg.com/amplify_video/1/vid/avc1/{w}x{h}/abc.mp4?tag=14"


def video(n=1, sizes=((320, 568), (720, 1280))):
    return {
        "type": "video",
        "url": VID.format(w=sizes[-1][0], h=sizes[-1][1]),
        "thumbnail_url": f"https://pbs.twimg.com/thumb{n}.jpg",
        "duration": 10.5,
        "formats": [{"url": "https://video.twimg.com/amplify_video/1/pl/x.m3u8", "container": "m3u8"}]
        + [{"url": VID.format(w=w, h=h), "container": "mp4", "bitrate": w * 1000} for w, h in sizes],
    }


PHOTO = {"type": "photo", "url": "https://pbs.twimg.com/media/p.jpg"}


def tweet(*media, text="hello"):
    return {"id": "123", "text": text, "author": {"name": "Pixy", "screen_name": "pixy"}, "media": {"all": list(media)}}


class Proc:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode, self.stdout, self.stderr = returncode, stdout, stderr


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(reclip, "DOWNLOAD_DIR", str(tmp_path / "downloads"))
    monkeypatch.setattr(reclip, "DATA_DIR", str(tmp_path / "data"))
    os.makedirs(reclip.DOWNLOAD_DIR)
    reclip.jobs.clear()
    return TestClient(reclip.app)


@pytest.fixture
def fx(monkeypatch):
    """Fake fxtwitter: set fx.tweet; calls are recorded."""
    class Fx:
        tweet = None
        calls = []

    def fake_fetch(user, tweet_id):
        Fx.calls.append((user, tweet_id))
        if Fx.tweet is None:
            raise ValueError("fxtwitter: down")
        return Fx.tweet

    monkeypatch.setattr(reclip, "fx_fetch", fake_fetch)
    return Fx


def fake_ytdlp(monkeypatch, handler):
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        return handler(cmd)

    monkeypatch.setattr(reclip.subprocess, "run", run)
    return calls


# --- helpers ---------------------------------------------------------------


@pytest.mark.parametrize("url,expected", [
    ("https://x.com/PixyDoodlee/status/2105383672908329402/video/1", ("PixyDoodlee", "2105383672908329402", 1)),
    ("https://twitter.com/a/status/5", ("a", "5", None)),
    ("https://mobile.twitter.com/a/status/5/photo/2?s=20", ("a", "5", 2)),
    ("https://fixupx.com/a/status/5", ("a", "5", None)),
    ("https://x.com/i/web/status/5", ("i", "5", None)),
    ("https://www.youtube.com/watch?v=x", None),
    ("https://x.com/a", None),
])
def test_parse_tweet_url(url, expected):
    assert reclip.parse_tweet_url(url) == expected


def test_error_line_prefers_last_error():
    stderr = "WARNING: a\nERROR: first\nERROR: [twitter] 1: No video could be found in this tweet\n  File x\n"
    assert reclip.error_line(stderr) == "ERROR: [twitter] 1: No video could be found in this tweet"
    assert reclip.error_line("just text\n") == "just text"
    assert reclip.error_line("") == "yt-dlp failed"


def test_fx_variants_best_first_mp4_only_one_per_height():
    v = video(sizes=((320, 568), (720, 1280), (480, 852)))
    v["formats"].append({"url": VID.format(w=720, h=1280) + "&dup", "container": "mp4", "bitrate": 1})
    v["formats"].append({"url": "https://evil.example/720x1280/x.mp4", "container": "mp4", "bitrate": 9e9})
    heights = [x["height"] for x in reclip.fx_variants(v)]
    assert heights == [1280, 852, 568]
    assert all(x["url"].startswith("https://video.twimg.com/") for x in reclip.fx_variants(v))


def test_fx_variants_gif_without_formats_uses_media_url():
    gif = {"type": "gif", "url": "https://video.twimg.com/tweet_video/g.mp4", "height": 300}
    assert reclip.fx_variants(gif) == [{"url": gif["url"], "height": 300, "bitrate": 0}]


def test_run_ytdlp_retries_with_impersonation_only_when_blocked(monkeypatch):
    calls = fake_ytdlp(monkeypatch, lambda cmd: Proc(0) if "--impersonate" in cmd
                       else Proc(1, stderr="ERROR: HTTP Error 403: Forbidden"))
    assert reclip.run_ytdlp(["-j", "u"], timeout=5).returncode == 0
    assert calls == [["yt-dlp", "-j", "u"], ["yt-dlp", "--impersonate", "chrome", "-j", "u"]]

    calls = fake_ytdlp(monkeypatch, lambda cmd: Proc(1, stderr="ERROR: Unsupported URL"))
    assert reclip.run_ytdlp(["-j", "u"], timeout=5).returncode == 1
    assert len(calls) == 1


# --- /api/info -------------------------------------------------------------

TWEET_URL = "https://x.com/pixy/status/123/video/1"


def test_info_uses_ytdlp_when_it_works(client, monkeypatch, fx):
    data = {"title": "t", "formats": [{"format_id": "a", "height": 720, "vcodec": "avc1", "tbr": 1}]}
    fake_ytdlp(monkeypatch, lambda cmd: Proc(0, stdout=json.dumps(data) + "\n"))
    res = client.post("/api/info", json={"url": TWEET_URL})
    assert res.status_code == 200
    assert res.json()["formats"] == [{"id": "a", "label": "720p", "height": 720}]
    assert fx.calls == []


def test_info_falls_back_to_fxtwitter_for_hidden_tweets(client, monkeypatch, fx):
    fake_ytdlp(monkeypatch, lambda cmd: Proc(1, stderr="ERROR: [twitter] 123: Video #1 is unavailable"))
    fx.tweet = tweet(video())
    res = client.post("/api/info", json={"url": TWEET_URL})
    assert res.status_code == 200
    body = res.json()
    assert body["source"] == "fxtwitter"
    assert body["title"] == "hello" and body["uploader"] == "Pixy" and body["duration"] == 10.5
    assert [f["id"] for f in body["formats"]] == ["fx-1280", "fx-568"]


def test_info_fx_index_counts_photos_like_ytdlp(client, monkeypatch, fx):
    fake_ytdlp(monkeypatch, lambda cmd: Proc(1, stderr="ERROR: nope"))
    fx.tweet = tweet(PHOTO, video(2))
    res = client.post("/api/info", json={"url": "https://x.com/pixy/status/123/video/2"})
    assert res.json()["thumbnail"].endswith("thumb2.jpg")

    res = client.post("/api/info", json={"url": "https://x.com/pixy/status/123/photo/1"})
    assert res.status_code == 400 and res.json()["error"] == "Media #1 is not a video"


def test_info_photo_only_tweet_says_so(client, monkeypatch, fx):
    fake_ytdlp(monkeypatch, lambda cmd: Proc(1, stderr="ERROR: No video could be found in this tweet"))
    fx.tweet = tweet(PHOTO)
    res = client.post("/api/info", json={"url": "https://x.com/pixy/status/123"})
    assert res.status_code == 400
    assert res.json()["error"] == "This post has no video (only images or text)"


def test_info_keeps_ytdlp_error_when_fxtwitter_is_down(client, monkeypatch, fx):
    fake_ytdlp(monkeypatch, lambda cmd: Proc(1, stderr="ERROR: Video #1 is unavailable"))
    res = client.post("/api/info", json={"url": TWEET_URL})
    assert res.status_code == 400 and res.json()["error"] == "ERROR: Video #1 is unavailable"


def test_info_no_fallback_for_other_sites(client, monkeypatch, fx):
    fake_ytdlp(monkeypatch, lambda cmd: Proc(1, stderr="ERROR: Unsupported URL"))
    res = client.post("/api/info", json={"url": "https://example.com/v"})
    assert res.status_code == 400 and fx.calls == []


def test_info_fallback_can_be_disabled(client, monkeypatch, fx):
    monkeypatch.setattr(reclip, "FXTWITTER_ENABLED", False)
    fake_ytdlp(monkeypatch, lambda cmd: Proc(1, stderr="ERROR: Video #1 is unavailable"))
    assert client.post("/api/info", json={"url": TWEET_URL}).status_code == 400
    assert fx.calls == []


# --- /api/expand -----------------------------------------------------------


def test_expand_splits_multi_video_posts(client, fx):
    fx.tweet = tweet(video(1), PHOTO, video(3))
    res = client.post("/api/expand", json={"url": "https://twitter.com/whoever/status/123?s=20"})
    assert res.json()["urls"] == ["https://x.com/pixy/status/123/video/1", "https://x.com/pixy/status/123/video/3"]


@pytest.mark.parametrize("url", ["https://x.com/pixy/status/123/video/1", "https://youtube.com/watch?v=1"])
def test_expand_leaves_other_urls_alone(client, fx, url):
    fx.tweet = tweet(video(), video())
    assert client.post("/api/expand", json={"url": url}).json()["urls"] == [url]
    assert fx.calls == []


def test_expand_single_video_or_failure_unchanged(client, fx):
    url = "https://x.com/pixy/status/123"
    fx.tweet = tweet(video())
    assert client.post("/api/expand", json={"url": url}).json()["urls"] == [url]
    fx.tweet = None
    assert client.post("/api/expand", json={"url": url}).json()["urls"] == [url]


# --- downloads -------------------------------------------------------------


def writes_file(ext):
    def handler(cmd):
        out = cmd[cmd.index("-o") + 1]
        with open(out.replace("%(ext)s", ext), "w") as f:
            f.write("x")
        return Proc(0)
    return handler


def run_job(url, format_choice="video", format_id=None, title="t"):
    reclip.jobs["j1"] = {"status": "downloading", "url": url, "title": title}
    reclip.run_download("j1", url, format_choice, format_id)
    return reclip.jobs["j1"]


def test_download_args_keep_chosen_quality_for_formats_with_audio():
    args = reclip.download_args("u", "o", "video", "hls-2116")
    assert args[args.index("-f") + 1] == "hls-2116+bestaudio/hls-2116/best"


def test_download_fx_format_goes_straight_to_direct_url(client, monkeypatch, fx):
    fx.tweet = tweet(video())
    calls = fake_ytdlp(monkeypatch, writes_file("mp4"))
    job = run_job(TWEET_URL, format_id="fx-568", title="a/b\nc")
    assert job["status"] == "done" and job["filename"] == "abc.mp4"
    assert len(calls) == 1 and calls[0][-1] == VID.format(w=320, h=568)


def test_download_falls_back_when_ytdlp_fails_on_tweet(client, monkeypatch, fx):
    fx.tweet = tweet(video())

    def handler(cmd):
        if cmd[-1].startswith("https://video.twimg.com/"):
            return writes_file("mp3")(cmd)
        return Proc(1, stderr="ERROR: Video #1 is unavailable")

    calls = fake_ytdlp(monkeypatch, handler)
    job = run_job(TWEET_URL, format_choice="audio")
    assert job["status"] == "done" and job["file"].endswith(".mp3")
    assert calls[-1][-1] == VID.format(w=720, h=1280) and "-x" in calls[-1]


def test_download_error_reported_for_other_sites(client, monkeypatch, fx):
    fake_ytdlp(monkeypatch, lambda cmd: Proc(1, stderr="ERROR: boom\n"))
    job = run_job("https://example.com/v")
    assert job == {**job, "status": "error", "error": "ERROR: boom"}
    assert fx.calls == []


def test_download_timeout(client, monkeypatch, fx):
    def handler(cmd):
        raise subprocess.TimeoutExpired(cmd, 300)

    fake_ytdlp(monkeypatch, handler)
    assert run_job("https://example.com/v")["error"] == "Download timed out (60 min limit)"
    assert not os.listdir(reclip.DOWNLOAD_DIR)


# --- history ---------------------------------------------------------------


@pytest.mark.parametrize("a,b", [
    ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42s", "https://youtu.be/dQw4w9WgXcQ?si=abc"),
    ("https://youtube.com/shorts/dQw4w9WgXcQ", "https://m.youtube.com/watch?feature=share&v=dQw4w9WgXcQ"),
    ("https://twitter.com/a/status/5?s=20", "https://x.com/b/status/5"),
    ("https://www.instagram.com/reel/Cx1/?igsh=zz&utm_source=ig", "https://instagram.com/reel/Cx1"),
    ("https://example.com/v?id=1&b=2", "https://example.com/v/?b=2&id=1"),
])
def test_history_key_same_video(a, b):
    assert reclip.history_key(a) == reclip.history_key(b)


@pytest.mark.parametrize("a,b", [
    ("https://x.com/a/status/5/video/1", "https://x.com/a/status/5/video/2"),
    ("https://example.com/v?id=1", "https://example.com/v?id=2"),
    ("https://youtu.be/dQw4w9WgXcQ", "https://youtu.be/aaaaaaaaaaa"),
])
def test_history_key_different_videos(a, b):
    assert reclip.history_key(a) != reclip.history_key(b)


def test_finished_download_is_remembered_and_reported_by_info(client, monkeypatch, fx):
    fake_ytdlp(monkeypatch, writes_file("mp3"))
    run_job("https://youtu.be/dQw4w9WgXcQ", format_choice="audio", title="Song")

    data = {"title": "Song", "formats": []}
    fake_ytdlp(monkeypatch, lambda cmd: Proc(0, stdout=json.dumps(data)))
    seen = client.post("/api/info", json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"}).json()["downloaded"]
    assert seen["title"] == "Song" and seen["format"] == "audio" and seen["at"]
    assert client.post("/api/info", json={"url": "https://youtu.be/other123456"}).json()["downloaded"] is None


def test_failed_download_is_not_remembered(client, monkeypatch, fx):
    fake_ytdlp(monkeypatch, lambda cmd: Proc(1, stderr="ERROR: boom"))
    run_job("https://example.com/v")
    assert reclip.history_lookup("https://example.com/v") is None


def test_info_via_fxtwitter_reports_history(client, monkeypatch, fx):
    reclip.history_record(TWEET_URL, "t", "video")
    fake_ytdlp(monkeypatch, lambda cmd: Proc(1, stderr="ERROR: [twitter] 123: Video #1 is unavailable"))
    fx.tweet = tweet(video())
    assert client.post("/api/info", json={"url": TWEET_URL}).json()["downloaded"]["format"] == "video"


def test_history_survives_bad_file_and_is_capped(client, monkeypatch):
    os.makedirs(reclip.DATA_DIR)
    with open(reclip.history_path(), "w") as f:
        f.write("{not json")
    assert reclip.history_lookup("https://example.com/1") is None

    monkeypatch.setattr(reclip, "HISTORY_MAX", 2)
    for n in (1, 2, 1, 3):
        reclip.history_record(f"https://example.com/{n}", str(n), "video")
    with open(reclip.history_path()) as f:
        assert [e["title"] for e in json.load(f).values()] == ["1", "3"]


def test_unwritable_history_does_not_break_downloads(client, monkeypatch, fx):
    with open(reclip.DATA_DIR, "w") as f:  # a file where the directory should be
        f.write("x")
    fake_ytdlp(monkeypatch, writes_file("mp4"))
    assert run_job("https://example.com/v")["status"] == "done"


def test_history_endpoint_newest_first_paged(client):
    for n in (1, 2, 3):
        reclip.history_record(f"https://example.com/{n}", str(n), "video")
    reclip.history_record("https://example.com/1", "1", "audio")  # downloaded again: now the newest
    body = client.get("/api/history?limit=2").json()
    assert body["total"] == 3
    assert [e["title"] for e in body["entries"]] == ["1", "3"]
    assert [e["title"] for e in client.get("/api/history?limit=2&offset=2").json()["entries"]] == ["2"]
    assert client.get("/api/history?limit=x").status_code == 400


def test_history_empty(client):
    assert client.get("/api/history").json() == {"entries": [], "total": 0}


def test_download_keeps_card_details_in_history(client, monkeypatch, fx):
    fake_ytdlp(monkeypatch, writes_file("mp4"))
    res = client.post("/api/download", json={
        "url": "https://example.com/v", "title": "T", "uploader": " Someone ", "duration": 61,
        "thumbnail": "https://img.example/t.jpg",
    })
    job_id = res.json()["job_id"]
    for _ in range(100):
        if reclip.jobs[job_id]["status"] != "downloading":
            break
        time.sleep(0.02)
    entry = client.get("/api/history").json()["entries"][0]
    assert entry == {**entry, "title": "T", "uploader": "Someone", "duration": 61,
                     "thumbnail": "https://img.example/t.jpg"}


@pytest.mark.parametrize("data", [
    {"thumbnail": "javascript:alert(1)", "duration": True, "uploader": "  "},
    {"thumbnail": 5, "duration": "61", "uploader": None},
])
def test_history_meta_drops_bad_values(data):
    assert reclip.history_meta(data) == {}


# --- forwarded headers and the shared job list --------------------------------


def test_clean_headers_keeps_only_safe_ones():
    raw = {"referer": "https://player.example/", "Origin": "https://player.example",
           "User-Agent": "Mozilla/5.0", "Cookie": "session=1", "Referer2": "x",
           "X-Evil": "1"}
    assert reclip.clean_headers(raw) == {"Referer": "https://player.example/",
                                         "Origin": "https://player.example",
                                         "User-Agent": "Mozilla/5.0"}


@pytest.mark.parametrize("raw", [
    None, "Referer: x", {"Referer": "javascript:alert(1)"}, {"Referer": "https://a/\r\nX: y"},
    {"Referer": 3}, {"User-Agent": "a" * 2000}, {"Origin": "  "},
])
def test_clean_headers_drops_bad_values(raw):
    assert reclip.clean_headers(raw) == {}


def test_info_passes_headers_to_ytdlp(client, monkeypatch):
    calls = fake_ytdlp(monkeypatch, lambda cmd: Proc(0, json.dumps({"title": "s", "formats": []})))
    res = client.post("/api/info", json={"url": "https://cdn.example/master.m3u8",
                                         "headers": {"Referer": "https://p.example/", "Cookie": "c"}})
    assert res.status_code == 200
    cmd = calls[0]
    assert cmd[cmd.index("--add-header") + 1] == "Referer:https://p.example/"
    assert not any("Cookie" in part for part in cmd)
    assert cmd[-1] == "https://cdn.example/master.m3u8"


def test_download_job_uses_its_headers(client, monkeypatch):
    calls = fake_ytdlp(monkeypatch, writes_file("mp4"))
    reclip.jobs["j1"] = {"status": "downloading", "url": "https://cdn.example/v.m3u8", "title": "t",
                         "headers": {"Referer": "https://p.example/"}}
    reclip.run_download("j1", "https://cdn.example/v.m3u8", "video", None)
    job = reclip.jobs["j1"]
    assert job["status"] == "done" and job["finished"]
    assert calls[0][calls[0].index("--add-header") + 1] == "Referer:https://p.example/"


def test_jobs_list_newest_first_with_details(client, monkeypatch):
    def no_thread(target, args, daemon=None):
        return types.SimpleNamespace(start=lambda: None)

    monkeypatch.setattr(reclip.threading, "Thread", no_thread)
    for n in (1, 2):
        res = client.post("/api/download", json={
            "url": f"https://v.example/{n}", "title": f"v{n}", "format": "audio" if n == 2 else "video",
            "thumbnail": "https://img.example/t.jpg", "duration": 12, "source": "extension",
            "headers": {"Referer": "https://p.example/", "Cookie": "no"}})
        assert res.status_code == 200
    jobs = client.get("/api/jobs").json()["jobs"]
    assert [j["title"] for j in jobs] == ["v2", "v1"]
    first = jobs[0]
    assert first["status"] == "downloading" and first["format"] == "audio"
    assert first["source"] == "extension" and first["headers"] == {"Referer": "https://p.example/"}
    assert first["thumbnail"] == "https://img.example/t.jpg" and first["duration"] == 12
    assert first["created"] and first["id"]
    assert client.get("/api/jobs?limit=1").json()["jobs"][0]["title"] == "v2"
    assert client.get("/api/jobs?limit=x").status_code == 400


def test_prune_jobs_keeps_running_ones(client, monkeypatch):
    monkeypatch.setattr(reclip, "JOBS_MAX", 3)
    reclip.jobs.update({
        "a": {"status": "done", "url": "a"}, "b": {"status": "downloading", "url": "b"},
        "c": {"status": "error", "url": "c"}, "d": {"status": "done", "url": "d"},
        "e": {"status": "done", "url": "e"},
    })
    reclip.prune_jobs()
    assert list(reclip.jobs) == ["b", "d", "e"]


# --- already downloaded? (cheap lookup for the extension) ---------------------


def wait_job(job_id):
    for _ in range(100):
        if reclip.jobs[job_id]["status"] != "downloading":
            return
        time.sleep(0.02)


def test_lookup_finds_video_and_its_page(client, monkeypatch, fx):
    fake_ytdlp(monkeypatch, writes_file("mp4"))
    res = client.post("/api/download", json={
        "url": "https://player.example/e/abc", "title": "T", "page": "https://site.example/post/1",
    })
    wait_job(res.json()["job_id"])
    for urls in (["https://player.example/e/abc"], ["https://www.site.example/post/1/?utm_source=x"]):
        match = client.post("/api/lookup", json={"urls": urls}).json()["match"]
        assert match["status"] == "done" and match["title"] == "T"
    assert client.post("/api/lookup", json={"urls": ["https://site.example/post/2"]}).json()["match"] is None


def test_lookup_reports_downloads_in_progress(client):
    reclip.jobs["j1"] = {"status": "downloading", "url": "https://v.example/1", "title": "Running",
                         "meta": {"page": "https://site.example/p"}}
    match = client.post("/api/lookup", json={"urls": ["https://site.example/p"]}).json()["match"]
    assert match["status"] == "downloading" and match["id"] == "j1"


@pytest.mark.parametrize("body", [{}, {"urls": "https://x.example"}])
def test_lookup_needs_a_list(client, body):
    assert client.post("/api/lookup", json=body).status_code == 400


def test_lookup_ignores_junk(client):
    res = client.post("/api/lookup", json={"urls": [5, None, "", "x" * 5000]})
    assert res.json() == {"match": None}


def test_history_meta_keeps_only_http_pages():
    assert reclip.history_meta({"page": "https://a.example/p"}) == {"page": "https://a.example/p"}
    assert reclip.history_meta({"page": "javascript:alert(1)"}) == {}


# --- download progress ----------------------------------------------------------


@pytest.mark.parametrize("line,expected", [
    ("RECLIP 500 1000 NA 2048.5 12 NA NA", {"percent": 50.0, "speed": 2048.5, "eta": 12, "bytes": 500.0}),
    ("RECLIP 300 NA 1200 NA NA 3 12", {"percent": 25.0, "speed": None, "eta": None, "bytes": 300.0}),
    ("RECLIP 300 NA 600 NA NA NA NA", {"percent": 50.0, "speed": None, "eta": None, "bytes": 300.0}),
    ("RECLIP 5 NA NA NA NA NA NA", {"percent": None, "speed": None, "eta": None, "bytes": 5.0}),
    ("RECLIP 2000 1000 NA NA 0 NA NA", {"percent": 100, "speed": None, "eta": 0, "bytes": 2000.0}),
])
def test_parse_progress(line, expected):
    assert reclip.parse_progress(line) == expected


@pytest.mark.parametrize("line", ["", "[download] 50%", "RECLIP 1 2 3", "RECLIP a b c d e f g"])
def test_parse_progress_ignores_other_lines(line):
    info = reclip.parse_progress(line)
    assert info is None or info["percent"] is None


def test_last_progress_reads_newest_line(tmp_path):
    path = tmp_path / "p"
    path.write_text("x\nRECLIP 1 10 NA NA NA NA NA\n[Merger] ...\nRECLIP 9 10 NA NA NA NA NA\nnoise\n")
    assert reclip.last_progress(str(path))["percent"] == 90.0
    assert reclip.last_progress(str(tmp_path / "missing")) is None


def test_watch_progress_counts_parts(tmp_path):
    path = tmp_path / "p"
    job, stop = {}, threading.Event()
    watcher = threading.Thread(target=reclip.watch_progress, args=(job, str(path), stop, 0.01))
    watcher.start()
    for line in ("RECLIP 9 10 NA NA NA NA NA", "RECLIP 1 10 NA NA NA NA NA"):
        path.write_text(line + "\n")
        for _ in range(100):
            if job.get("progress", {}).get("bytes") == float(line.split()[1]):
                break
            time.sleep(0.01)
    stop.set()
    watcher.join()
    assert job["progress"]["percent"] == 10.0 and job["progress"]["part"] == 2


def test_download_reports_progress_while_running(client, monkeypatch):
    seen = {}

    def handler(cmd):
        assert "--progress-template" in cmd and cmd[0] == "yt-dlp"
        progress_file = handler.stdout
        progress_file.write("RECLIP 50 100 NA 1000 5 NA NA\n")
        progress_file.flush()
        for _ in range(200):
            seen.update(client.get("/api/jobs").json()["jobs"][0])
            if seen.get("progress"):
                break
            time.sleep(0.01)
        out = cmd[cmd.index("-o") + 1]
        with open(out.replace("%(ext)s", "mp4"), "w") as f:
            f.write("x")
        return Proc(0)

    def run(cmd, **kwargs):
        handler.stdout = kwargs.get("stdout")
        return handler(cmd)

    monkeypatch.setattr(reclip.subprocess, "run", run)
    monkeypatch.setattr(reclip, "PROGRESS_EVERY", 0.01)
    res = client.post("/api/download", json={"url": "https://example.com/v"})
    job_id = res.json()["job_id"]
    for _ in range(300):
        if reclip.jobs[job_id]["status"] != "downloading":
            break
        time.sleep(0.02)
    assert seen["progress"]["percent"] == 50.0
    assert reclip.jobs[job_id]["status"] == "done"
    assert client.get("/api/jobs").json()["jobs"][0]["progress"] is None
