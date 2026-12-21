# liteLogger

Minimal HTTP/MCP log sink backed by SQLite. Services POST log entries to it over the network instead of (or in addition to) writing to local files.

## Run

```bash
uv sync
uv run uvicorn main:app --host 0.0.0.0 --port 8000
```

Run it as a single process — writes are serialized with an in-process lock, so multiple workers would not coordinate correctly against the same SQLite file.

## Auth

Set `LITELOGGER_TOKEN` to require a bearer token on `/log` and `/logs`:

```bash
LITELOGGER_TOKEN=some-secret uv run uvicorn main:app --port 8000
```

Requests must then send `Authorization: Bearer some-secret`. This also protects `/mcp` (see below). If `LITELOGGER_TOKEN` is unset, everything is open (fine for local dev only).

## Endpoints

- `GET /health` — liveness check.
- `POST /log` — body: `{"entry": "...", "env": "prod", "app": "api", "type": "INFO"}`. `type` is one of `INFO`, `WARNING`, `ERROR`.
- `GET /logs` — query params: `type`, `date_from`, `date_to`, `env`, `app`, `entry` (supports `*` wildcard).
- `GET /tail` — Server-Sent Events stream of new log entries as they're written. Same filters as `/logs` except `date_from`/`date_to`. `curl -N "http://localhost:8000/tail?type=ERROR"`.
- `/mcp` — MCP server exposing a `search_logs` tool for use from an MCP client.

## Use from Claude Code

liteLogger exposes an MCP server at `/mcp` (streamable HTTP), so `search_logs` can be called directly from Claude Code instead of curling `/logs` by hand.

```bash
claude mcp add --transport http litelogger http://localhost:8000/mcp --header "Authorization: Bearer some-secret"
```

Point the URL at wherever the server actually runs (not necessarily `localhost`), and drop the `--header` flag if `LITELOGGER_TOKEN` isn't set.

## Notes

- Storage is a single SQLite file (`liteLogger.db`) in WAL mode. Fine for low/moderate write volume from a handful of internal services; not a replacement for a real log pipeline at scale.
- No retry/buffering is done by the server — if a write fails, the caller is responsible for retrying or dropping it.
