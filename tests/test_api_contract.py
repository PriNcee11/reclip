"""What the browser extension relies on: error shape, status codes and extra fields.

FastAPI's defaults differ from the Flask version ({"detail": ...}, 422), so these
pin the contract down.
"""

import asyncio

import pytest
from fastapi.testclient import TestClient

import app as reclip


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(reclip, "DOWNLOAD_DIR", str(tmp_path / "downloads"))
    monkeypatch.setattr(reclip, "DATA_DIR", str(tmp_path / "data"))
    reclip.jobs.clear()
    return TestClient(reclip.app)


@pytest.mark.parametrize("path", ["/api/info", "/api/expand", "/api/playlist", "/api/download"])
@pytest.mark.parametrize("body", [{}, {"url": "  "}])
def test_missing_url_is_400_with_error(client, path, body):
    res = client.post(path, json=body)
    assert res.status_code == 400
    assert res.json() == {"error": "No URL provided"}


def test_bad_types_are_400_not_422(client):
    res = client.post("/api/info", json={"url": 5})
    assert res.status_code == 400
    assert "url" in res.json()["error"]


def test_body_that_is_not_json_is_400(client):
    res = client.post("/api/info", content=b"{nope", headers={"Content-Type": "application/json"})
    assert res.status_code == 400 and res.json()["error"]


@pytest.mark.parametrize("path", ["/api/status/nope", "/api/file/nope", "/api/nothing-here"])
def test_not_found_is_404_with_error(client, path):
    res = client.get(path)
    assert res.status_code == 404 and "error" in res.json()


def test_unknown_body_fields_are_ignored(client):
    res = client.post("/api/lookup", json={"urls": [], "whatever": {"x": 1}})
    assert res.status_code == 200 and res.json() == {"match": None}


def test_status_reports_progress_with_its_part(client):
    reclip.jobs["j1"] = {"status": "downloading", "url": "u", "progress": {"percent": 5.0, "part": 2}}
    body = client.get("/api/status/j1").json()
    assert body["progress"]["percent"] == 5.0 and body["progress"]["part"] == 2


def test_openapi_documents_the_api(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert {"/api/info", "/api/download", "/api/jobs", "/api/jobs/events"} <= set(paths)


def first_event(limit=50):
    async def take():
        stream = reclip.job_events(limit)
        try:
            return await anext(stream)
        finally:
            await stream.aclose()
    return asyncio.run(take())


def test_events_stream_sends_the_job_list(client):
    reclip.jobs["j1"] = {"status": "downloading", "url": "https://v.example/1", "title": "T",
                         "meta": {"thumbnail": "https://img.example/t.jpg"}}
    event = first_event()
    assert event.event == "jobs"
    job = event.data["jobs"][0]
    assert job["id"] == "j1" and job["status"] == "downloading" and job["thumbnail"].endswith("t.jpg")


def test_events_stream_sends_again_only_on_change(client, monkeypatch):
    monkeypatch.setattr(reclip, "EVENTS_EVERY", 0.01)
    monkeypatch.setattr(reclip, "EVENTS_KEEPALIVE", 0.03)

    async def take(n):
        stream = reclip.job_events(50)
        out = []
        try:
            async for item in stream:
                out.append(item)
                if len(out) == 1:
                    reclip.jobs["j2"] = {"status": "downloading", "url": "u2"}
                if len(out) == n:
                    return out
        finally:
            await stream.aclose()

    first, changed, ping = asyncio.run(take(3))
    assert first.data == {"jobs": []}
    assert changed.data["jobs"][0]["id"] == "j2"
    assert ping.comment == "keep-alive" and ping.data is None
