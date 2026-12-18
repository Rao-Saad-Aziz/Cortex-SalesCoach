"""Database, audio storage and account helpers.

Two backends are supported:

* SQLite (default, local development)::

      DATABASE_URL=sqlite:///data/salescoach.db

* PostgreSQL / Supabase (production, Vercel)::

      DATABASE_URL=postgresql://user:pass@host:5432/postgres

The rest of the app uses one small DB API (``db()`` yielding a connection
whose cursor uses ``?`` placeholders and returns dict-like rows) so that
callers do not need to know which backend is active.
"""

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

DEFAULT_URL = "sqlite:///data/salescoach.db"


def database_kind(url=None):
    url = url or os.getenv("DATABASE_URL", DEFAULT_URL)
    if url.startswith("sqlite:///"):
        return "sqlite"
    if url.startswith(("postgres://", "postgresql://")):
        return "postgres"
    raise RuntimeError("DATABASE_URL must be sqlite:///... or postgresql://...")


class _PgRow:
    """Dict-like view over a psycopg row (also supports integer indexing)."""

    def __init__(self, cursor, row):
        self._names = [d[0] for d in cursor.description]
        self._row = tuple(row)

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._row[key]
        return self._row[self._names.index(key)]

    def keys(self):
        return list(self._names)

    def get(self, key, default=None):
        try:
            return self[key]
        except (ValueError, IndexError):
            return default

    def __iter__(self):
        return iter(self._names)

    def __len__(self):
        return len(self._row)


class _PgCursor:
    """Converts ``?`` placeholders to psycopg's ``%s`` and rows to dict-like."""

    def __init__(self, raw):
        self._raw = raw

    @property
    def description(self):
        return self._raw.description

    def execute(self, sql, params=()):
        sql = sql.replace("?", "%s")
        # A literal question mark can appear via json strings; none of the
        # application queries use '?' inside a literal, so this is safe.
        self._raw.execute(sql, params)
        return self

    def __iter__(self):
        for row in self._raw:
            yield _PgRow(self._raw, row)

    def executemany(self, sql, seq):
        return self._raw.executemany(sql.replace("?", "%s"), seq)

    def fetchone(self):
        row = self._raw.fetchone()
        return None if row is None else _PgRow(self._raw, row)

    def fetchall(self):
        return [_PgRow(self._raw, r) for r in self._raw.fetchall()]

    def __getattr__(self, name):
        return getattr(self._raw, name)


class _PgConnection:
    """Thin psycopg wrapper exposing the sqlite-style API used by the app."""

    def __init__(self, raw):
        self._raw = raw

    def cursor(self):
        return _PgCursor(self._raw.cursor())

    def execute(self, sql, params=()):
        if self._raw.info.transaction_status == 0:
            self._raw.execute("SET LOCAL search_path TO salescoach")
        return self.cursor().execute(sql, params)

    def commit(self):
        return self._raw.commit()

    def rollback(self):
        return self._raw.rollback()

    def close(self):
        return self._raw.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type:
            self._raw.rollback()
        else:
            self._raw.commit()
        return False


class _SqliteConnection(sqlite3.Connection):
    """SQLite connection with a cursor that yields dict-like rows."""

    def execute(self, sql, params=()):
        return _SqliteCursor(super().execute(sql, params))


class _SqliteCursor:
    def __init__(self, raw):
        self._raw = raw

    @property
    def description(self):
        return self._raw.description

    def execute(self, sql, params=()):
        return _SqliteCursor(self._raw.execute(sql, params))

    def fetchone(self):
        return self._raw.fetchone()

    def fetchall(self):
        return self._raw.fetchall()

    @property
    def rowcount(self):
        return self._raw.rowcount

    def __iter__(self):
        return iter(self._raw)

    def __getattr__(self, name):
        return getattr(self._raw, name)


@contextmanager
def db():
    """Yield a connection with ``?`` params and dict-like rows for either backend."""
    url = os.getenv("DATABASE_URL", DEFAULT_URL)
    kind = database_kind(url)
    if kind == "sqlite":
        path = Path(url[10:]).resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, timeout=30, factory=_SqliteConnection)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()
    else:
        import psycopg

        raw = psycopg.connect(url, prepare_threshold=None, connect_timeout=7)
        conn = _PgConnection(raw)
        try:
            with conn:
                yield conn
        finally:
            conn.close()


def storage():
    """Local audio directory, used by the SQLite/local worker only.

    On Vercel, Supabase Storage is used instead (see audio.py).
    """
    path = Path(os.getenv("AUDIO_STORAGE_DIR", "data/audio")).resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users(
    name TEXT PRIMARY KEY, team TEXT NOT NULL, role TEXT NOT NULL,
    password TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS calls_v2(
    id TEXT PRIMARY KEY, title TEXT NOT NULL, owner TEXT NOT NULL
        REFERENCES users(name),
    created TEXT DEFAULT CURRENT_TIMESTAMP, duration DOUBLE PRECISION NOT NULL,
    mapping TEXT NOT NULL, status TEXT NOT NULL,
    turns TEXT NOT NULL DEFAULT '[]', report TEXT, error TEXT,
    revision INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS jobs(
    call_id TEXT PRIMARY KEY REFERENCES calls_v2(id), state TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS calls_by_owner ON calls_v2(owner, created);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def _migrate_sqlite(c):
    if c.execute("PRAGMA user_version").fetchone()[0] < 1:
        for statement in SCHEMA_SQL.strip().split(";"):
            if statement.strip():
                c.execute(statement)
        c.execute("PRAGMA user_version=1")


def _migrate_postgres(c):
    c.execute("SELECT pg_advisory_xact_lock(790021344)")
    c.execute("CREATE SCHEMA IF NOT EXISTS salescoach")
    c.execute(
        "CREATE TABLE IF NOT EXISTS recordings(id TEXT PRIMARY KEY, data BYTEA NOT NULL)"
    )
    c.execute("CREATE TABLE IF NOT EXISTS schema_meta(version INTEGER PRIMARY KEY)")
    for statement in SCHEMA_SQL.strip().split(";"):
        if statement.strip():
            c.execute(statement)
    if not c.execute("SELECT 1 FROM schema_meta WHERE version=1").fetchone():
        c.execute("INSERT INTO schema_meta VALUES (1)")


def migrate():
    """Create schema and bootstrap the admin account; returns the session secret."""
    with db() as c:
        if database_kind() == "sqlite":
            c.execute("PRAGMA journal_mode=WAL")
            _migrate_sqlite(c)
            ignore = "INSERT OR IGNORE INTO settings VALUES ('secret',?)"
        else:
            _migrate_postgres(c)
            ignore = (
                "INSERT INTO settings(key,value) VALUES ('secret',?) "
                "ON CONFLICT (key) DO NOTHING"
            )
        c.execute(ignore, (secrets.token_hex(48),))
        if not c.execute("SELECT 1 FROM users WHERE name='admin'").fetchone():
            c.execute(
                "INSERT INTO users(name,team,role,password) "
                "VALUES ('admin','cortex','manager',?)",
                (
                    password_hash(
                        os.getenv("ADMIN_PASSWORD")
                        or (
                            secrets.token_urlsafe(32)
                            if os.getenv("VERCEL")
                            else "admin123"
                        )
                    ),
                ),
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
            "INSERT INTO users(name,team,role,password) VALUES (?,?,?,?)",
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
