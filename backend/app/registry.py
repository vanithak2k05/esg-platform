"""Dynamic agent registry: I/O schemas, tools, live status, enable/disable, run statistics."""
from __future__ import annotations

from . import db

REGISTRY: dict[str, dict] = {}


def register(cls):
    inst = cls()
    REGISTRY[inst.name] = {"instance": inst, "enabled": True, "status": "idle", "last_error": None}
    return cls


def set_status(name: str, status: str, error: str | None = None):
    if name in REGISTRY:
        REGISTRY[name]["status"] = status
        if error is not None:
            REGISTRY[name]["last_error"] = error


def is_enabled(name: str) -> bool:
    return name in REGISTRY and REGISTRY[name]["enabled"]


def describe() -> list[dict]:
    stats = {r["agent"]: r for r in db.query(
        "SELECT agent, COUNT(*) runs, SUM(status='failed') failures, SUM(status='success') ok, AVG(duration_ms) avg_ms, MAX(finished_at) last_run "
        "FROM agent_runs GROUP BY agent")}
    out = []
    for n, r in REGISTRY.items():
        a = r["instance"]
        s = stats.get(n, {})
        out.append({"name": n, "description": a.description, "input_schema": a.input_schema, "output_schema": a.output_schema,
                    "tools": a.tools, "enabled": r["enabled"], "status": r["status"] if r["enabled"] else "disabled",
                    "last_error": r["last_error"], "runs": s.get("runs") or 0, "failures": s.get("failures") or 0,
                    "avg_ms": round(s["avg_ms"], 1) if s.get("avg_ms") else None, "last_run": s.get("last_run")})
    return out
