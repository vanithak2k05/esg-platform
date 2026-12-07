"""Thin SQLite helper. One connection per call (safe under FastAPI threads)."""
import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import config

_lock = threading.RLock()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


@contextmanager
def conn():
    with _lock:
        c = sqlite3.connect(config.DB_PATH, timeout=30)
        c.row_factory = sqlite3.Row
        try:
            yield c
            c.commit()
        finally:
            c.close()


def init_db() -> None:
    sql = (Path(__file__).parent / "schema.sql").read_text()
    with conn() as c:
        c.executescript(sql)


def execute(sql: str, params: tuple = ()) -> None:
    with conn() as c:
        c.execute(sql, params)


def insert(table: str, row: dict) -> None:
    cols = ",".join(row)
    q = ",".join("?" * len(row))
    vals = [json.dumps(v) if isinstance(v, (dict, list)) else v for v in row.values()]
    with conn() as c:
        c.execute(f"INSERT OR REPLACE INTO {table} ({cols}) VALUES ({q})", vals)


def update(table: str, id_: str, fields: dict) -> None:
    sets = ",".join(f"{k}=?" for k in fields)
    vals = [json.dumps(v) if isinstance(v, (dict, list)) else v for v in fields.values()]
    with conn() as c:
        c.execute(f"UPDATE {table} SET {sets} WHERE id=?", (*vals, id_))


def query(sql: str, params: tuple = ()) -> list[dict]:
    with conn() as c:
        return [dict(r) for r in c.execute(sql, params).fetchall()]


def one(sql: str, params: tuple = ()) -> dict | None:
    rows = query(sql, params)
    return rows[0] if rows else None


def jload(s, default=None):
    if s is None or s == "":
        return default
    try:
        return json.loads(s)
    except (TypeError, ValueError):
        return default


def audit(workflow_id, entity_type, entity_id, event, actor="system", detail=None) -> None:
    insert("audit_events", {
        "id": new_id("aud"), "workflow_id": workflow_id, "entity_type": entity_type,
        "entity_id": entity_id, "event": event, "actor": actor,
        "detail": json.dumps(detail) if detail is not None else None, "at": now(),
    })
