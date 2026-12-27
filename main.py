import asyncio
import json
import os

from fastapi import Depends, FastAPI, Request
from fastapi.responses import StreamingResponse
from fastmcp import FastMCP
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from sqlmodel import Session, func, select

from auth import mcp_auth, require_token
from db import DEFAULT_QUERY_LIMIT, _apply_filters, engine, insert_log, search_logs
from models import LogEntry, LogEntryCreate, LogType

LOG_RATE_LIMIT = os.environ.get("LITELOGGER_LOG_RATE_LIMIT", "60/minute")

mcp = FastMCP("litelogger")
mcp.tool(name="search_logs")(search_logs)

mcp_app = mcp.http_app(path="/")

limiter = Limiter(key_func=get_remote_address)

app = FastAPI(lifespan=mcp_app.lifespan)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.mount("/mcp", mcp_app)
app.middleware("http")(mcp_auth)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/logs", dependencies=[Depends(require_token)])
def get_logs(date_from: str | None = None, date_to: str | None = None, env: str | None = None, app: str | None = None, entry: str | None = None, type: LogType = LogType.INFO, limit: int = DEFAULT_QUERY_LIMIT):
    return search_logs(type=type, date_from=date_from, date_to=date_to, env=env, app=app, entry=entry, limit=limit)


@app.get("/tail", dependencies=[Depends(require_token)])
def tail_logs(env: str | None = None, app: str | None = None, entry: str | None = None, type: LogType = LogType.INFO):
    async def event_stream():
        with Session(engine) as session:
            last_id = session.exec(select(func.coalesce(func.max(LogEntry.id), 0))).one()
            while True:
                statement = _apply_filters(select(LogEntry), type, None, None, env, app, entry)
                statement = statement.where(LogEntry.id > last_id).order_by(LogEntry.id)
                rows = session.exec(statement).all()
                for row in rows:
                    last_id = row.id
                    yield f"data: {json.dumps(row.model_dump(mode='json'))}\n\n"
                await asyncio.sleep(1)

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.post("/log", dependencies=[Depends(require_token)])
@limiter.limit(LOG_RATE_LIMIT)
def log_entry(request: Request, entry: LogEntryCreate):
    saved = insert_log(LogEntry(**entry.model_dump()))
    return {"status": "logged", "entry": saved}
