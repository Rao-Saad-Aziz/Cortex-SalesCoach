import json, wave
import pytest
from fastapi.testclient import TestClient
import analysis_engine as ae
import worker
from store import ROOT, create_user, migrate


@pytest.fixture
def studio(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + str(tmp_path / "studio.db"))
    monkeypatch.setenv("AUDIO_STORAGE_DIR", str(tmp_path / "audio"))
    for key in ("GROQ_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    migrate()
    from app import app

    for n, team, role in [
        ("m", "West", "manager"),
        ("a", "West", "rep"),
        ("b", "West", "rep"),
        ("east", "East", "manager"),
    ]:
        create_user(n, team, role, "test-local-only")
    c = TestClient(app, headers={"X-SalesCoach": "1"})
    return c


def auth(c, name):
    assert (
        c.post(
            "/api/login", json={"name": name, "password": "test-local-only"}
        ).status_code
        == 200
    )


def upload(c):
    res = c.post(
        "/api/calls",
        data=dict(title="Invoice trial", rep="a", mapping="left"),
        files={
            "recording": (
                "demo.wav",
                (ROOT / "assets/demo.wav").read_bytes(),
                "audio/wav",
            )
        },
    )
    assert res.status_code == 202, res.text
    return res.json()["id"]


def test_demo(studio):
    d = studio.get("/api/calls/demo").json()
    assert d["score"] == 85 and d["metrics"]["customer"] > 0
    with wave.open(str(ROOT / "assets/demo.wav")) as f:
        assert f.getnchannels() == 2
    assert (
        studio.get(
            "/api/calls/demo/audio", headers={"Range": "bytes=0-127"}
        ).status_code
        == 206
    )
    assert ae.validate(json.dumps(d["report"]), d["turns"])
    assert studio.get("/api/team").status_code == 401


def test_roles_retry_edit(studio, monkeypatch):
    c = studio
    auth(c, "a")
    cid = upload(c)
    url = "/api/calls/" + cid
    fixture = c.get("/api/calls/demo").json()
    monkeypatch.setattr(worker, "transcribe", lambda *a: fixture["turns"])
    assert worker.process_one()
    d = c.get(url).json()
    assert d["turns"] and "GROQ_API_KEY" in d["error"]
    monkeypatch.setattr(
        worker, "transcribe", lambda *a: pytest.fail("transcribed twice")
    )
    for _ in range(2):
        assert c.post(url + "/retry").is_success
    monkeypatch.setattr(worker, "analyze", lambda t: fixture["report"])
    assert worker.process_one() and not worker.process_one()
    # A new client signs in after the first request, reading persisted state.
    from app import app

    c = TestClient(app, headers={"X-SalesCoach": "1"})
    auth(c, "a")
    assert c.get(url).json()["score"] == 85
    body = {
        "role": "customer",
        "split_time": 1,
        "first_words": 2,
        "second_role": "unknown",
        "revision": 0,
    }
    assert c.post(url + "/turns/t1", json=body).is_success
    assert c.post(url + "/turns/t1", json=body).status_code == 409
    edited = c.get(url).json()
    assert edited["report"] is None and edited["metrics"] is None
    assert len(edited["turns"]) == len(d["turns"]) + 1
    unresolved = next(t for t in edited["turns"] if t["role"] == "unknown")
    assert c.post(
        url + "/turns/" + unresolved["id"], json={"role": "rep", "revision": 1}
    ).is_success
    corrected = c.get(url).json()
    assert corrected["metrics"]["customer"] == pytest.approx(
        d["metrics"]["customer"] + 1, abs=0.01
    )
    assert corrected["metrics"]["rep"] == pytest.approx(
        d["metrics"]["rep"] - 1, abs=0.01
    )
    auth(c, "b")
    assert c.get(url).status_code == c.get(url + "/audio").status_code == 404
    assert c.post(url + "/retry").status_code == 404
    auth(c, "east")
    assert c.get(url + "/audio").status_code == 404 and c.get("/api/team").json() == []
    auth(c, "m")
    assert c.get(url).is_success and c.get(url + "/audio").is_success
    stats = {i["rep"]: i for i in c.get("/api/team").json()}
    assert stats["a"]["calls"] == 1 and stats["b"]["calls"] == 0


def test_providers(studio, monkeypatch):
    sample = studio.get("/api/calls/demo").json()
    t = sample["turns"]
    report = sample["report"]
    import httpx

    for provider in ("groq", "openrouter"):
        monkeypatch.setenv("LLM_PROVIDER", provider)
        monkeypatch.setenv(provider.upper() + "_API_KEY", "test")
        monkeypatch.setenv(provider.upper() + "_MODEL", "configured-free-model")

        def response(url, **kw):
            assert provider in url and kw["json"]["model"] == "configured-free-model"
            return httpx.Response(
                200, json={"choices": [{"message": {"content": json.dumps(report)}}]}
            )

        monkeypatch.setattr(httpx, "post", response)
        assert ae.analyze(t) == report
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(429))
    with pytest.raises(ae.Recoverable, match="quota"):
        ae.analyze(t)
    report["goal"]["evidence"]["quote"] = "invented quotation"
    calls = []

    def invalid(*a, **k):
        calls.append(1)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": json.dumps(report)}}]}
        )

    monkeypatch.setattr(httpx, "post", invalid)
    with pytest.raises(ae.Recoverable, match="validation"):
        ae.analyze(t)
    assert len(calls) == 2


def test_channel_math_and_validation(studio, monkeypatch):
    from media import transcribe
    import numpy as np

    seen = []

    def fake(signal, **kwargs):
        seen.append(signal)
        return {
            "chunks": [
                {"timestamp": (0.0, 5.0 if len(seen) == 1 else 10.0), "text": "sample"}
            ]
        }

    monkeypatch.setattr("media.recognizer", lambda: fake)
    turns = transcribe(ROOT / "assets/demo.wav", "right")
    assert [t["role"] for t in turns] == ["customer", "rep"]
    assert ae.metrics(turns)["rep_pct"] == 66.7 and not np.array_equal(*seen)
    auth(studio, "a")
    res = studio.post(
        "/api/calls",
        data=dict(title="Bad", rep="a", mapping="mixed"),
        files={"recording": ("fake.wav", b"abc")},
    )
    assert res.status_code == 422


def test_rep_signup_and_builtin_manager(studio):
    client = studio
    rep = {"name": "sam", "password": "test-signup-123"}
    for extra in ({"role": "manager"}, {"team": "East"}):
        assert client.post("/api/register", json=rep | extra).status_code == 422
    assert client.post("/api/register", json=rep | {"name": "Admin"}).status_code == 409
    assert client.post("/api/register", json=rep).status_code == 201
    assert client.get("/api/config").json()["user"] == dict(
        name="sam", role="rep", team="cortex"
    )
    assert client.get("/api/team").status_code == 403
    client.post("/api/logout")
    assert client.post("/api/register", json=rep).status_code == 409
    migrate()
    assert client.post(
        "/api/login", json={"name": "admin", "password": "admin123"}
    ).is_success
    assert client.post("/api/register", json=rep | {"name": "mel"}).status_code == 201
    assert {r["rep"] for r in client.get("/api/team").json()} == {"sam", "mel"}
    client.post("/api/logout")
    assert client.post("/api/login", json=rep).is_success
