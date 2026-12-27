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

## Limits

- `POST /log` is rate-limited per client IP, default `60/minute` (override with `LITELOGGER_LOG_RATE_LIMIT`, e.g. `"10/second"`). Exceeding it returns `429`.
- `entry`, `env`, `app` are capped at 4000 characters each; `type` must be one of `DEBUG`, `INFO`, `WARNING`, `ERROR`. Invalid input returns `422`.
- `GET /logs` returns at most `LITELOGGER_DEFAULT_LIMIT` rows (default 500) unless you pass `?limit=`, capped at `LITELOGGER_MAX_LIMIT` (default 5000).

## Endpoints

- `GET /health` — liveness check.
- `POST /log` — body: `{"entry": "...", "env": "prod", "app": "api", "type": "INFO"}`. `type` is one of `DEBUG`, `INFO`, `WARNING`, `ERROR`.
- `GET /logs` — query params: `type`, `date_from`, `date_to`, `env`, `app`, `entry` (supports `*` wildcard), `limit`. `created_at` in responses is always UTC, without a timezone suffix.
- `GET /tail` — Server-Sent Events stream of new log entries as they're written. Same filters as `/logs` except `date_from`/`date_to`/`limit`. `curl -N "http://localhost:8000/tail?type=ERROR"`.
- `/mcp` — MCP server exposing a `search_logs` tool for use from an MCP client.

## Use from Claude Code

liteLogger exposes an MCP server at `/mcp` (streamable HTTP), so `search_logs` can be called directly from Claude Code instead of curling `/logs` by hand.

```bash
claude mcp add --transport http litelogger http://localhost:8000/mcp --header "Authorization: Bearer some-secret"
```

Point the URL at wherever the server actually runs (not necessarily `localhost`), and drop the `--header` flag if `LITELOGGER_TOKEN` isn't set.

## Schema migrations

Schema changes are managed with [Alembic](https://alembic.sqlalchemy.org/). The app runs pending migrations automatically on startup — no manual step needed to get an existing database up to date.

To add a schema change: update the `SQLModel` in `models.py`, then generate a migration:

```bash
uv run alembic revision --autogenerate -m "describe the change"
```

Review the generated file in `alembic/versions/` before committing — autogenerate doesn't always get constraints (e.g. SQLite `CHECK`) right on its own.

## Notes

- Storage is a single SQLite file (`liteLogger.db`) in WAL mode via SQLAlchemy/SQLModel. Fine for low/moderate write volume from a handful of internal services; not a replacement for a real log pipeline at scale. Swapping to another database is mostly a matter of changing the connection URL in `db.py`.
- No retry/buffering is done by the server — if a write fails, the caller is responsible for retrying or dropping it.
