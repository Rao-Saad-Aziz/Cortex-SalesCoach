"""Single local worker, protected by an OS lock released on process exit."""

import json
import sys
import threading
import logging
from filelock import FileLock, Timeout
from analysis_engine import analyze, Recoverable
from media import transcribe
from store import db, migrate, storage


def stage(cid, status):
    with db() as c:
        c.execute("UPDATE calls_v2 SET status=? WHERE id=?", (status, cid))


def process_one():
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute(
            "SELECT c.* FROM calls_v2 c JOIN jobs j ON j.call_id=c.id WHERE j.state='queued' ORDER BY c.created LIMIT 1"
        ).fetchone()
        if not row:
            return False
        cid = row["id"]
        c.execute("UPDATE jobs SET state='working' WHERE call_id=?", (cid,))
    try:
        turns = json.loads(row["turns"])
        if not turns:
            stage(cid, "Transcribing")
            turns = transcribe(storage() / (cid + ".wav"), row["mapping"])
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
    return True


def watch_launcher(stop):
    # EOF also arrives when the parent terminal closes unexpectedly.
    sys.stdin.buffer.read(1)
    stop.set()


def main():
    stop = threading.Event()
    if "--supervised" in sys.argv:
        threading.Thread(target=watch_launcher, args=(stop,), daemon=True).start()
    migrate()
    lock = FileLock(str(storage() / ".worker.lock"))
    reported = False
    while not stop.is_set():
        try:
            lock.acquire(timeout=1)
        except Timeout:
            if not reported:
                print(
                    "Worker lock busy. Waiting for the previous worker to exit. "
                    "If this persists, check the audio folder permissions.",
                    flush=True,
                )
                reported = True
            continue
        try:
            with db() as c:
                c.execute("UPDATE jobs SET state='queued' WHERE state='working'")
            while not stop.is_set():
                if not process_one():
                    stop.wait(0.8)
        finally:
            lock.release()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
