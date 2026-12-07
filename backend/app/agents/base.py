"""Agent contract and workflow context shared by all 12 agents."""
from __future__ import annotations

import time
from typing import Any, Callable

from .. import db


class AgentError(Exception):
    """Raised by an agent for a failure that may be retried by the orchestrator."""


class Ctx:
    """Execution context passed to every agent: shared state, tool tracking, agent-to-agent calls."""

    def __init__(self, workflow_id: str, params: dict, state: dict):
        self.workflow_id = workflow_id
        self.params = params
        self.state = state  # persisted checkpoint: {"outputs": {task_id: output}, "inject": {...}}
        self.current_run_id: str | None = None

    # -- observability ------------------------------------------------------
    def log_tool(self, agent: str, tool: str, target: str, status: str, latency_ms: float, detail: Any = None):
        db.insert("tool_calls", {"id": db.new_id("tool"), "workflow_id": self.workflow_id, "agent": agent, "tool": tool,
                                 "target": str(target)[:300], "status": status, "latency_ms": round(latency_ms, 2),
                                 "detail": None if detail is None else str(detail)[:1000], "at": db.now()})

    def tool(self, agent: str, tool: str, target: str, fn: Callable, *a, **kw):
        t0 = time.perf_counter()
        try:
            r = fn(*a, **kw)
            self.log_tool(agent, tool, target, "ok", (time.perf_counter() - t0) * 1000)
            return r
        except Exception as e:  # noqa: BLE001
            self.log_tool(agent, tool, target, "error", (time.perf_counter() - t0) * 1000, repr(e))
            raise

    def call_agent(self, caller: str, name: str, params: dict) -> dict:
        """Direct agent-to-agent call (recorded so the trace shows inter-agent communication)."""
        from ..registry import REGISTRY
        t0 = time.perf_counter()
        out = REGISTRY[name]["instance"].run(self, params)
        self.log_tool(caller, "agent_call", f"{caller} -> {name}", "ok", (time.perf_counter() - t0) * 1000, str(params.get("action", ""))[:100])
        return out

    def audit(self, entity_type, entity_id, event, actor="system", detail=None):
        db.audit(self.workflow_id, entity_type, entity_id, event, actor, detail)


class BaseAgent:
    name = ""
    description = ""
    input_schema: dict = {}
    output_schema: dict = {}
    tools: list[str] = []

    def run(self, ctx: Ctx, params: dict) -> dict:  # pragma: no cover - interface
        raise NotImplementedError
