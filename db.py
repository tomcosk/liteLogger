import os
from threading import Lock

from sqlalchemy import text
from sqlmodel import Session, create_engine, select

import migrations
from models import LogEntry, LogType

DEFAULT_QUERY_LIMIT = int(os.environ.get("LITELOGGER_DEFAULT_LIMIT", "500"))
MAX_QUERY_LIMIT = int(os.environ.get("LITELOGGER_MAX_LIMIT", "5000"))

# shared across request threads: WAL allows concurrent reads during a write,
# and the lock serializes writes (sqlite only allows one writer at a time anyway)
DB_PATH = os.environ.get("LITELOGGER_DB_PATH", "liteLogger.db")
engine = create_engine(f"sqlite:///{DB_PATH}", connect_args={"check_same_thread": False})
write_lock = Lock()

with engine.connect() as conn:
    conn.execute(text("PRAGMA journal_mode=WAL"))

migrations.run(engine)


def _apply_filters(statement, type: LogType, date_from, date_to, env, app, entry):
    statement = statement.where(LogEntry.type == type)
    if date_from:
        statement = statement.where(LogEntry.created_at >= date_from)
    if date_to:
        statement = statement.where(LogEntry.created_at <= date_to)
    if env:
        statement = statement.where(LogEntry.env == env)
    if app:
        statement = statement.where(LogEntry.app == app)
    if entry:
        if "*" in entry:
            statement = statement.where(LogEntry.entry.like(entry.replace("*", "%")))
        else:
            statement = statement.where(LogEntry.entry == entry)
    return statement


def search_logs(
    type: LogType = LogType.INFO,
    date_from: str | None = None,
    date_to: str | None = None,
    env: str | None = None,
    app: str | None = None,
    entry: str | None = None,
    limit: int = DEFAULT_QUERY_LIMIT,
):
    """Search stored logs, optionally filtered by level, date range, environment, app, or entry text.

    type: one of DEBUG, INFO, WARNING, ERROR (default INFO).
    date_from / date_to: ISO timestamps (e.g. "2026-01-01 00:00:00"), inclusive bounds.
    env: exact environment match (e.g. "prod").
    app: exact app match (e.g. "api", "websocket").
    entry: exact match, or a "*" wildcard pattern (e.g. "timeout*") for partial match.
    limit: max rows to return (default 500, capped at 5000).
    """
    limit = max(1, min(limit, MAX_QUERY_LIMIT))
    statement = _apply_filters(select(LogEntry), type, date_from, date_to, env, app, entry)
    statement = statement.order_by(LogEntry.id.desc()).limit(limit)
    with Session(engine) as session:
        logs = [row.model_dump() for row in session.exec(statement)]
    return {"logs": logs}


def insert_log(entry: LogEntry) -> LogEntry:
    with write_lock, Session(engine) as session:
        session.add(entry)
        session.commit()
        session.refresh(entry)
        return entry
