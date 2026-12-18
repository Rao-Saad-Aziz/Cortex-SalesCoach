import json
import hmac
import os
from pathlib import Path
from tempfile import mkstemp
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, Form, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.sessions import SessionMiddleware

from analysis_engine import metrics, overall, RUBRIC, SCALE, Recoverable
from audio import (
    DEMO,
    backend as audio_backend,
    read as read_audio,
    save as save_audio,
    signed_url as audio_signed_url,
)
from home import render as home_page
from media import decode, inspect_audio
from store import create_user, database_kind, db, migrate, valid, ROOT

app = FastAPI(title="Cortex SalesCoach")
app.add_middleware(
    SessionMiddleware,
    secret_key=os.environ["SESSION_SECRET"] if os.getenv("VERCEL") else migrate(),
    same_site="strict",
    https_only=os.getenv("COOKIE_SECURE", "false").lower() == "true",
    max_age=28800,
)


@app.middleware("http")
async def boundary(request, call_next):
    if (
        request.method not in ("GET", "HEAD", "OPTIONS")
        and request.headers.get("X-SalesCoach") != "1"
    ):
        return JSONResponse({"detail": "Use the same-origin SalesCoach client."}, 403)
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "private, no-store"
    return response


from functools import lru_cache
from fastapi import BackgroundTasks
from starlette.concurrency import run_in_threadpool


@lru_cache
def initialize_database():
    migrate()


@app.middleware("http")
async def initialize(request, call_next):
    path = request.url.path
    public = (
        path in ("/api/config", "/api/calls")
        and request.method == "GET"
        and not request.cookies.get("session")
    )
    if (
        os.getenv("VERCEL")
        and path.startswith("/api/")
        and not public
        and path not in ("/api/calls/demo", "/api/calls/demo/audio")
    ):
        try:
            await run_in_threadpool(initialize_database)
        except Exception as exc:
            print(
                "Database initialization failed",
                type(exc).__name__,
                getattr(exc, "sqlstate", None),
            )
            return JSONResponse(
                {
                    "detail": "SalesCoach could not connect to Supabase. Check database configuration."
                },
                503,
            )
    return await call_next(request)


def actor(r):
    with db() as c:
        row = c.execute(
            "SELECT name,team,role FROM users WHERE name=?", (r.session.get("name"),)
        ).fetchone()
    if not row:
        raise HTTPException(401, "Sign in to your workspace.")
    return dict(row)


def scope(u):
    if u["role"] == "manager":
        return "owner IN (SELECT name FROM users WHERE team=?)", u["team"]
    return "owner=?", u["name"]


def owned(c, cid, u):
    where, arg = scope(u)
    row = c.execute(
        "SELECT * FROM calls_v2 WHERE id=? AND " + where, (cid, arg)
    ).fetchone()
    if not row:
        raise HTTPException(404, "Call unavailable.")
    return dict(row)


def detail(row):
    row = dict(row)
    for k in ("turns", "report"):
        if isinstance(row[k], str):
            row[k] = json.loads(row[k])
    return {**row, "metrics": metrics(row["turns"]), "score": overall(row["report"])}


def sample():
    return json.loads((ROOT / "assets/demo.json").read_text())


def enqueue(c, cid):
    """Insert a queued job if one is not already present."""
    if database_kind() == "sqlite":
        c.execute("INSERT OR IGNORE INTO jobs VALUES(?,'queued')", (cid,))
    else:
        c.execute(
            "INSERT INTO jobs(call_id,state) VALUES(?,'queued') "
            "ON CONFLICT (call_id) DO NOTHING",
            (cid,),
        )


def begin_write(c):
    """Take a write lock ('BEGIN IMMEDIATE' on SQLite, plain BEGIN on PG)."""
    if database_kind() == "sqlite":
        c.execute("BEGIN IMMEDIATE")


@app.get("/api/config")
def config(r: Request):
    user = actor(r) if r.session.get("name") else None
    reps = []
    if user:
        with db() as c:
            reps = (
                [
                    x[0]
                    for x in c.execute(
                        "SELECT name FROM users WHERE team=? AND role='rep' ORDER BY name",
                        (user["team"],),
                    )
                ]
                if user["role"] == "manager"
                else [user["name"]]
            )
    return dict(
        user=user,
        reps=reps,
        hosted=bool(os.getenv("VERCEL")),
        provider=os.getenv("LLM_PROVIDER", "groq"),
        max_mb=int(os.getenv("MAX_MB", "60")),
        max_minutes=int(os.getenv("MAX_MINUTES", "30")),
        rubric=RUBRIC,
        scale=SCALE,
    )


class Login(BaseModel):
    name: str = Field(max_length=120)
    password: str = Field(max_length=512)


class Registration(BaseModel, extra="forbid"):
    name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=10, max_length=512)


@app.post("/api/register", status_code=201)
def register(r: Request, data: Registration):
    name = data.name.strip()
    if not name or name.casefold() == "admin":
        raise HTTPException(409, "Choose a different username.")
    user = actor(r) if r.session.get("name") else None
    if user and user["role"] != "manager":
        raise HTTPException(403, "Sign out before registering a new account.")
    if user:
        team = user["team"]
    else:
        with db() as c:
            admin = c.execute(
                "SELECT team FROM users WHERE name='admin' AND role='manager'"
            ).fetchone()
        if not admin:
            raise HTTPException(
                409,
                "The admin username is already assigned to a rep. Contact your manager.",
            )
        team = admin["team"]
    try:
        create_user(name, team, "rep", data.password)
    except Exception as exc:
        if database_kind() == "sqlite":
            import sqlite3

            if not isinstance(exc, sqlite3.IntegrityError):
                raise
        else:
            import psycopg

            if not isinstance(exc, psycopg.errors.UniqueViolation):
                raise
        raise HTTPException(
            409, "This username is taken. Choose another or sign in."
        ) from None
    if not user:
        r.session.clear()
        r.session["name"] = name
    return {"name": name}


@app.post("/api/login")
def login(r: Request, data: Login):
    with db() as c:
        row = c.execute(
            "SELECT password FROM users WHERE name=?", (data.name,)
        ).fetchone()
    if os.getenv("VERCEL") and data.name == "admin":
        configured = os.getenv("ADMIN_PASSWORD")
        if not configured:
            raise HTTPException(
                503,
                "Set ADMIN_PASSWORD in Vercel Production and redeploy to enable admin login.",
            )
        authenticated = row and hmac.compare_digest(
            data.password.encode(), configured.encode()
        )
    else:
        authenticated = row and valid(data.password, row[0])
    if not authenticated:
        raise HTTPException(401, "Check your username and password.")
    r.session.clear()
    r.session["name"] = data.name
    return {"ok": True}


@app.post("/api/logout")
def logout(r: Request):
    r.session.clear()
    return {"ok": True}


@app.get("/api/calls")
def library(r: Request):
    rows = []
    if r.session.get("name"):
        where, arg = scope(actor(r))
        with db() as c:
            for row in c.execute(
                "SELECT id,title,owner,status,created,duration,report FROM calls_v2 WHERE "
                + where
                + " ORDER BY created DESC",
                (arg,),
            ):
                d = dict(row)
                report = d.pop("report")
                d["score"] = overall(json.loads(report)) if report else None
                rows.append(d)
    d = sample()
    return rows + [
        {
            k: d[k]
            for k in ("id", "title", "owner", "duration", "created", "demo", "status")
        }
        | {"score": overall(d["report"])}
    ]


@app.get("/api/calls/{cid}")
def get_call(cid: str, r: Request):
    if cid == "demo":
        return detail(sample())
    with db() as c:
        return detail(owned(c, cid, actor(r)))


@app.get("/api/calls/{cid}/audio")
def audio(cid: str, r: Request):
    if cid == "demo":
        return FileResponse(DEMO, media_type="audio/wav")
    with db() as c:
        owned(c, cid, actor(r))
    if audio_backend() == "supabase":
        from fastapi.responses import RedirectResponse

        return RedirectResponse(audio_signed_url(cid))
    from fastapi.responses import Response

    try:
        data = read_audio(cid)
    except (FileNotFoundError, OSError):
        raise HTTPException(404, "Original audio is unavailable.") from None
    if audio_backend() == "postgres":
        import re

        match = re.fullmatch(r"bytes=(\d+)-(\d*)", r.headers.get("range", ""))
        start, end = 0, len(data) - 1
        if match:
            start = int(match[1])
            end = min(end, int(match[2] or end))
        if end < start:
            return Response(
                status_code=416, headers={"Content-Range": f"bytes */{len(data)}"}
            )
        headers = {"Accept-Ranges": "bytes"}
        if match or len(data) > 4000000:
            end = min(end, start + 3999999)
            headers["Content-Range"] = f"bytes {start}-{end}/{len(data)}"
            return Response(
                data[start : end + 1], 206, headers=headers, media_type="audio/wav"
            )
    return Response(content=data, media_type="audio/wav")


@app.post("/api/calls", status_code=202)
def upload(
    tasks: BackgroundTasks,
    r: Request,
    title: str = Form(min_length=1, max_length=160),
    rep: str = Form(),
    mapping: Literal["left", "right", "mixed"] = Form(),
    recording: UploadFile = File(),
):
    u = actor(r)
    if rep not in config(r)["reps"]:
        raise HTTPException(403, "Choose a rep in your workspace.")
    cid = uuid4().hex
    tmp_name = None
    decoded_name = None
    try:
        from tempfile import gettempdir

        scratch = Path(os.getenv("AUDIO_SCRATCH", gettempdir()))
        scratch.mkdir(parents=True, exist_ok=True)
        # Close the temp file before FFmpeg reads it: Windows denies shared
        # access to a file still held open by NamedTemporaryFile.
        fd, tmp_name = mkstemp(dir=scratch)
        with os.fdopen(fd, "wb") as tmp:
            maximum = int(os.getenv("MAX_MB", "60")) * 1_000_000
            while chunk := recording.file.read(1024 * 1024):
                if tmp.tell() + len(chunk) > maximum:
                    raise HTTPException(413, "Recording exceeds the upload limit.")
                tmp.write(chunk)

        fd, decoded_name = mkstemp(dir=scratch, suffix=".wav")
        os.close(fd)
        if os.getenv("VERCEL"):
            from hosted import normalize

            duration = normalize(tmp_name, decoded_name, mapping)
        else:
            _, channels = inspect_audio(tmp_name)
            if mapping != "mixed" and channels != 2:
                raise HTTPException(422, "Choose mixed audio for a mono recording.")
            duration, _ = decode(tmp_name, decoded_name)
        if audio_backend() != "postgres":
            save_audio(cid, Path(decoded_name).read_bytes())
        with db() as c:
            c.execute(
                "INSERT INTO calls_v2(id,title,owner,duration,mapping,status) VALUES(?,?,?,?,?,'Queued')",
                (cid, title.strip() or "Untitled call", rep, duration, mapping),
            )
            if audio_backend() == "postgres":
                c.execute(
                    "INSERT INTO recordings VALUES(?,?)",
                    (cid, Path(decoded_name).read_bytes()),
                )
            enqueue(c, cid)
    except Exception as exc:
        if isinstance(exc, Recoverable):
            raise HTTPException(422, str(exc)) from exc
        raise
    finally:
        if tmp_name:
            Path(tmp_name).unlink(missing_ok=True)
        if decoded_name:
            Path(decoded_name).unlink(missing_ok=True)
    if os.getenv("VERCEL"):
        from worker import process_one

        tasks.add_task(process_one, cid)
    return {"id": cid}


@app.post("/api/calls/{cid}/retry")
def retry(tasks: BackgroundTasks, cid: str, r: Request):
    u = actor(r)
    with db() as c:
        begin_write(c)
        row = owned(c, cid, u)
        if row["status"] == "Needs attention":
            enqueue(c, cid)
            c.execute(
                "UPDATE calls_v2 SET status='Queued',error=NULL WHERE id=?", (cid,)
            )
    if os.getenv("VERCEL"):
        from worker import process_one

        tasks.add_task(process_one, cid)
    return {"id": cid}


class Edit(BaseModel):
    revision: int
    role: Literal["rep", "customer", "unknown"]
    split_time: float | None = None
    second_role: Literal["rep", "customer", "unknown"] = "unknown"
    first_words: int | None = None


@app.post("/api/calls/{cid}/turns/{tid}")
def edit(tasks: BackgroundTasks, cid: str, tid: str, r: Request, data: Edit):
    u = actor(r)
    with db() as c:
        begin_write(c)
        row = owned(c, cid, u)
        if (
            row["revision"] != data.revision
            or c.execute(
                "SELECT 1 FROM jobs WHERE call_id=? AND state='working'", (cid,)
            ).fetchone()
        ):
            raise HTTPException(
                409, "The call changed or is being processed. Refresh and try again."
            )
        turns = json.loads(row["turns"])
        turn = next((t for t in turns if t["id"] == tid), None)
        if not turn:
            raise HTTPException(404, "Turn unavailable.")
        turn["role"] = data.role
        if data.split_time is not None:
            words = turn["text"].split()
            if (
                not turn["start"] < data.split_time < turn["end"]
                or not data.first_words
                or not 0 < data.first_words < len(words)
            ):
                raise HTTPException(
                    422, "Split inside the turn and leave words on both sides."
                )
            turns.append(
                {
                    **turn,
                    "id": uuid4().hex,
                    "start": data.split_time,
                    "text": " ".join(words[data.first_words :]),
                    "role": data.second_role,
                }
            )
            turn.update(end=data.split_time, text=" ".join(words[: data.first_words]))
            turns.sort(key=lambda t: t["start"])
        c.execute(
            "UPDATE calls_v2 SET turns=?,revision=revision+1,report=NULL,error=NULL,status='Queued' WHERE id=?",
            (json.dumps(turns), cid),
        )
        enqueue(c, cid)
    if os.getenv("VERCEL"):
        from worker import process_one

        tasks.add_task(process_one, cid)
    return {"id": cid}


@app.get("/api/team")
def team(r: Request, start: str = "", end: str = ""):
    u = actor(r)
    if u["role"] != "manager":
        raise HTTPException(403, "Manager access required.")
    with db() as c:
        reps = [
            x[0]
            for x in c.execute(
                "SELECT name FROM users WHERE team=? AND role='rep'", (u["team"],)
            )
        ]
        output = []
        for rep in reps:
            if database_kind() == "sqlite":
                team_sql = (
                    "SELECT report FROM calls_v2 WHERE owner=? AND "
                    "substr(created,1,10) BETWEEN ? AND ?"
                )
                team_args = (rep, start or "0001-01-01", end or "9999-12-31")
            else:
                team_sql = (
                    "SELECT report FROM calls_v2 WHERE owner=? AND "
                    "created::date BETWEEN ?::date AND ?::date"
                )
                team_args = (rep, start or "0001-01-01", end or "9999-12-31")
            rows = c.execute(team_sql, team_args).fetchall()
            reports = [json.loads(x[0]) for x in rows if x[0]]
            scores = [s for a in reports if (s := overall(a)) is not None]

            def mean(values):
                return round(sum(values) / len(values), 1) if values else None

            output.append(
                dict(
                    rep=rep,
                    calls=len(rows),
                    eligible=len(scores),
                    score=mean(scores),
                    rubric={
                        k: mean([a[k]["points"] for a in reports if a.get(k)])
                        for k in RUBRIC
                    },
                )
            )
        return output


@app.post("/api/jobs/run", include_in_schema=False)
def run_jobs(r: Request):
    """Process queued jobs on demand (Vercel cron / Background Function).

    Protect with CRON_SECRET when set: send it as a Bearer token or the
    ``x-vercel-cron`` header value.
    """
    secret = os.getenv("CRON_SECRET")
    if secret:
        supplied = r.headers.get("authorization", "").removeprefix("Bearer ")
        if supplied != secret and r.headers.get("x-vercel-cron") != secret:
            raise HTTPException(401, "Invalid cron secret.")
    from worker import process_one

    processed = 0
    while processed < int(os.getenv("JOBS_PER_RUN", "1")):
        if not process_one():
            break
        processed += 1
    return {"processed": processed}


@app.get("/home", response_class=HTMLResponse, include_in_schema=False)
def guide():
    return home_page()


if (ROOT / "web/dist").is_dir():
    app.mount("/", StaticFiles(directory=ROOT / "web/dist", html=True), name="studio")
