import os
from threading import Lock

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from fastmcp import FastMCP
import sqlite3

LITELOGGER_TOKEN = os.environ.get("LITELOGGER_TOKEN")


def require_token(authorization: str | None = Header(default=None)):
    if not LITELOGGER_TOKEN:
        return
    if authorization != f"Bearer {LITELOGGER_TOKEN}":
        raise HTTPException(status_code=401, detail="Unauthorized")

mcp = FastMCP("litelogger")

# shared across request threads: WAL allows concurrent reads during a write,
# and the lock serializes writes (sqlite only allows one writer at a time anyway)
DB_PATH = os.environ.get("LITELOGGER_DB_PATH", "liteLogger.db")
conn = sqlite3.connect(DB_PATH, check_same_thread=False)
conn.row_factory = sqlite3.Row
conn.execute("PRAGMA journal_mode=WAL")
write_lock = Lock()

conn.execute("""
CREATE TABLE IF NOT EXISTS logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry TEXT NOT NULL,
    env TEXT NOT NULL,
    app TEXT NOT NULL DEFAULT '',
    type TEXT CHECK(type IN ('INFO', 'WARNING', 'ERROR')) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)
""")
existing_columns = {row[1] for row in conn.execute("PRAGMA table_info(logs)")}
if "app" not in existing_columns:
    conn.execute("ALTER TABLE logs ADD COLUMN app TEXT NOT NULL DEFAULT ''")
conn.commit()


MAX_LIMIT = 1000
DEFAULT_LIMIT = 100


def search_logs(
    type: str = "INFO",
    date_from: str | None = None,
    date_to: str | None = None,
    env: str | None = None,
    app: str | None = None,
    entry: str | None = None,
    limit: int = DEFAULT_LIMIT,
    offset: int = 0,
):
    """Search stored logs, optionally filtered by level, date range, environment, app, or entry text.

    type: one of INFO, WARNING, ERROR (default INFO).
    date_from / date_to: ISO timestamps (e.g. "2026-01-01 00:00:00"), inclusive bounds.
    env: exact environment match (e.g. "prod").
    app: exact app match (e.g. "api", "websocket").
    entry: exact match, or a "*" wildcard pattern (e.g. "timeout*") for partial match.
    limit: max rows to return (default 100, max 1000).
    offset: rows to skip, for pagination.
    """
    log_entry = entry
    if type not in ["INFO", "WARNING", "ERROR"]:
        return {"error": "Invalid log type"}
    limit = max(1, min(limit, MAX_LIMIT))
    offset = max(0, offset)

    query = "SELECT * FROM logs"
    if type or date_from or date_to or env or app:
        query += " WHERE 1=1"
    params = []
    if type:
        query += " AND type = ?"
        params.append(type)
    if date_from:
        query += " AND created_at >= ?"
        params.append(date_from)
    if date_to:
        query += " AND created_at <= ?"
        params.append(date_to)
    if env:
        query += " AND env = ?"
        params.append(env)
    if app:
        query += " AND app = ?"
        params.append(app)
    if log_entry:
        if "*" in log_entry:
            query += " AND entry LIKE ?"
            params.append(log_entry.replace("*", "%"))
        else:
            query += " AND entry = ?"
            params.append(log_entry)
    query += " LIMIT ? OFFSET ?"
    params.append(limit)
    params.append(offset)
    cursor = conn.execute(query, tuple(params))
    logs = [dict(row) for row in cursor.fetchall()]
    return {"logs": logs}


mcp.tool(name="search_logs")(search_logs)

mcp_app = mcp.http_app(path="/")

app = FastAPI(lifespan=mcp_app.lifespan)
app.mount("/mcp", mcp_app)


@app.middleware("http")
async def mcp_auth(request, call_next):
    if LITELOGGER_TOKEN and request.url.path.startswith("/mcp"):
        if request.headers.get("authorization") != f"Bearer {LITELOGGER_TOKEN}":
            return JSONResponse({"detail": "Unauthorized"}, status_code=401)
    return await call_next(request)


@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/logs", dependencies=[Depends(require_token)])
def get_logs(date_from: str | None = None, date_to: str | None = None, env: str | None = None, app: str | None = None, entry: str | None = None, type: str = "INFO", limit: int = DEFAULT_LIMIT, offset: int = 0):
    return search_logs(type=type, date_from=date_from, date_to=date_to, env=env, app=app, entry=entry, limit=limit, offset=offset)

@app.post("/log", dependencies=[Depends(require_token)])
def log_entry(entry: dict):
    log_text = entry.get("entry", "")
    env = entry.get("env", "")
    log_type = entry.get("type", "INFO")
    if not log_text or not env:
        raise HTTPException(status_code=400, detail="'entry' and 'env' are required")
    if log_type not in ["INFO", "WARNING", "ERROR"]:
        raise HTTPException(status_code=400, detail="Invalid log type")
    with write_lock:
        conn.execute("INSERT INTO logs (entry, env, app, type) VALUES (?, ?, ?, ?)", (log_text, env, entry.get("app", ""), log_type))
        conn.commit()
    return {"status": "logged", "entry": entry}