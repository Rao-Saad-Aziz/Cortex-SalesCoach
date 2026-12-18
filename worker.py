"""Background job processor.

Two modes:

* Local supervision (unchanged workflow)::

      python worker.py --supervised

  holds an OS file lock for a single local process and polls for queued jobs.

* Serverless / on-demand::

      python -c "import worker; worker.process_one()"

  processes at most one queued job. A Vercel cron or Background Function can
  call this repeatedly. Job claiming uses ``SELECT ... FOR UPDATE SKIP LOCKED``
  on PostgreSQL so multiple invocations cannot claim the same job, and an OS
  file lock on SQLite for the single-host case.
"""

import json
import logging
import os
import sys
import threading
from contextlib import contextmanager

from filelock import FileLock, Timeout

from analysis_engine import analyze, Recoverable
from media import transcribe
from store import database_kind, db, migrate

AUDIO_SCRATCH = os.getenv("AUDIO_SCRATCH", None)


def stage(cid, status):
    with db() as c:
        c.execute("UPDATE calls_v2 SET status=? WHERE id=?", (status, cid))


def _claim(c, cid=None):
    """Atomically claim one queued job, returning its call row or None."""
    if database_kind() == "postgres":
        # psycopg starts a transaction automatically.
        row = c.execute(
            "SELECT c.* FROM calls_v2 c JOIN jobs j ON j.call_id=c.id "
            "WHERE j.state='queued' AND (?::text IS NULL OR c.id=?) ORDER BY c.created LIMIT 1 FOR UPDATE OF j SKIP LOCKED",
            (cid, cid),
        ).fetchone()
        if row:
            c.execute("UPDATE jobs SET state='working' WHERE call_id=?", (row["id"],))
        c.commit()
        return row
    c.execute("BEGIN IMMEDIATE")
    row = c.execute(
        "SELECT c.* FROM calls_v2 c JOIN jobs j ON j.call_id=c.id "
        "WHERE j.state='queued' ORDER BY c.created LIMIT 1"
    ).fetchone()
    if row:
        c.execute("UPDATE jobs SET state='working' WHERE call_id=?", (row["id"],))
    c.commit()
    return row


def _audio_path(cid):
    """Return a readable WAV path, downloading from Supabase Storage if needed."""
    from audio import backend, read as read_audio
    from pathlib import Path

    if backend() in ("postgres", "supabase"):
        scratch = Path(AUDIO_SCRATCH or os.getenv("AUDIO_SCRATCH", "/tmp"))
        scratch.mkdir(parents=True, exist_ok=True)
        target = scratch / (cid + ".wav")
        target.write_bytes(read_audio(cid))
        return str(target)
    return str(
        Path(os.getenv("AUDIO_STORAGE_DIR", "data/audio")).resolve() / (cid + ".wav")
    )


def process_one(cid=None):
    with db() as c:
        row = _claim(c, cid)
    if not row:
        return False
    cid = row["id"]
    scratch = None
    try:
        turns = json.loads(row["turns"])
        if not turns:
            stage(cid, "Transcribing")
            path = _audio_path(cid)
            if AUDIO_SCRATCH and str(path).startswith(AUDIO_SCRATCH):
                scratch = path
            if os.getenv("VERCEL"):
                from hosted import transcribe_groq

                turns = transcribe_groq(path, row["mapping"])
            else:
                turns = transcribe(path, row["mapping"])
            with db() as c:
                c.execute(
                    "UPDATE calls_v2 SET turns=? WHERE id=?", (json.dumps(turns), cid)
                )
        stage(cid, "Reviewing")
        report = analyze(turns)
        status = (
            "Speaker review" if any(t["role"] == "unknown" for t in turns) else "Ready"
        )
        with db() as c:
            c.execute(
                "UPDATE calls_v2 SET report=?,status=?,error=NULL WHERE id=?",
                (json.dumps(report), status, cid),
            )
            c.execute("DELETE FROM jobs WHERE call_id=?", (cid,))
    except Exception as exc:
        logging.warning("Job %s stopped (%s)", cid, type(exc).__name__)
        message = (
            str(exc)
            if isinstance(exc, Recoverable)
            else "Processing stopped. Check the worker dependencies and retry."
        )
        with db() as c:
            c.execute(
                "UPDATE calls_v2 SET status='Needs attention',error=? WHERE id=?",
                (message, cid),
            )
            c.execute("DELETE FROM jobs WHERE call_id=?", (cid,))
    finally:
        if scratch and os.path.exists(scratch):
            os.remove(scratch)
    return True


def watch_launcher(stop):
    # EOF also arrives when the parent terminal closes unexpectedly.
    sys.stdin.buffer.read(1)
    stop.set()


@contextmanager
def local_lock():
    lock = FileLock(
        str(
            __import__("pathlib")
            .Path(os.getenv("AUDIO_STORAGE_DIR", "data/audio"))
            .resolve()
            / ".worker.lock"
        )
    )
    try:
        lock.acquire(timeout=1)
    except Timeout:
        yield False
        return
    try:
        yield True
    finally:
        lock.release()


def main():
    stop = threading.Event()
    if "--supervised" in sys.argv:
        threading.Thread(target=watch_launcher, args=(stop,), daemon=True).start()
    migrate()
    reported = False
    while not stop.is_set():
        with local_lock() as acquired:
            if not acquired:
                if not reported:
                    print(
                        "Worker lock busy. Waiting for the previous worker to exit. "
                        "If this persists, check the audio folder permissions.",
                        flush=True,
                    )
                    reported = True
                continue
            with db() as c:
                c.execute("UPDATE jobs SET state='queued' WHERE state='working'")
            while not stop.is_set():
                if not process_one():
                    stop.wait(0.8)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
