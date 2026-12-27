import os

from fastapi import Header, HTTPException
from fastapi.responses import JSONResponse

LITELOGGER_TOKEN = os.environ.get("LITELOGGER_TOKEN")


def require_token(authorization: str | None = Header(default=None)):
    if not LITELOGGER_TOKEN:
        return
    if authorization != f"Bearer {LITELOGGER_TOKEN}":
        raise HTTPException(status_code=401, detail="Unauthorized")


async def mcp_auth(request, call_next):
    if LITELOGGER_TOKEN and request.url.path.startswith("/mcp"):
        if request.headers.get("authorization") != f"Bearer {LITELOGGER_TOKEN}":
            return JSONResponse({"detail": "Unauthorized"}, status_code=401)
    return await call_next(request)
