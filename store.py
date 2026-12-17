from contextlib import contextmanager
import hashlib
import hmac
import os
import secrets
import sqlite3
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")


@contextmanager
def db():
    url = os.getenv("DATABASE_URL", "sqlite:///data/salescoach.db")
    if not url.startswith("sqlite:///"):
        raise RuntimeError("Use a sqlite:/// DATABASE_URL.")
    path = Path(url[10:]).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def storage():
    path = Path(os.getenv("AUDIO_STORAGE_DIR", "data/audio")).resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def migrate():
    with db() as c:
        c.execute("PRAGMA journal_mode=WAL")
        if c.execute("PRAGMA user_version").fetchone()[0] < 1:
            c.executescript((ROOT / "migrations/001.sql").read_text())
        c.execute(
            "INSERT OR IGNORE INTO settings VALUES ('secret',?)",
            (secrets.token_hex(48),),
        )
        # The settings insert above serializes first startup across API and worker.
        if not c.execute("SELECT 1 FROM users WHERE name='admin'").fetchone():
            c.execute(
                "INSERT INTO users VALUES ('admin','cortex','manager',?)",
                (password_hash(os.getenv("ADMIN_PASSWORD") or "admin123"),),
            )
        return (
            os.getenv("SESSION_SECRET")
            or c.execute("SELECT value FROM settings WHERE key='secret'").fetchone()[0]
        )


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    return (
        salt
        + ":"
        + hashlib.scrypt(password.encode(), salt=salt.encode(), n=16384, r=8, p=1).hex()
    )


def valid(password, stored):
    return hmac.compare_digest(password_hash(password, stored.split(":")[0]), stored)


def create_user(name, team, role, password):
    if (
        role not in ("manager", "rep")
        or not name.strip()
        or not team.strip()
        or len(password) < 10
    ):
        raise ValueError(
            "Use a name, team, valid role, and a password of at least 10 characters."
        )
    with db() as c:
        c.execute(
            "INSERT INTO users VALUES (?,?,?,?)",
            (name, team, role, password_hash(password)),
        )


if __name__ == "__main__":
    import argparse, getpass

    p = argparse.ArgumentParser()
    p.add_argument("name")
    p.add_argument("team")
    p.add_argument("role", choices=["rep", "manager"])
    args = p.parse_args()
    migrate()
    create_user(args.name, args.team, args.role, getpass.getpass("New password: "))
