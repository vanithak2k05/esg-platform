"""Agents: Planner, Orchestrator (checkpointed workflow engine)."""
from __future__ import annotations

import json
import re
import threading
import time
import traceback

from .. import config, db, llm, registry, store
from ..engines.extract import strict_period
from ..registry import register
from .base import AgentError, BaseAgent, Ctx


@register
class PlannerAgent(BaseAgent):
    name = "planner"
    description = "Turns an ESG objective + available inputs into a dependency-ordered task plan. Tasks are chosen dynamically (web research only when there are gaps/URLs, mapping only when questionnaires exist, ...)."
    input_schema = {"objective": "str", "has_documents": "bool", "questionnaire_ids": "list", "urls": "list", "use_web": "bool"}
    output_schema = {"plan": "list[{id,agent,params,depends_on,why}]", "inferred": "dict"}
    tools = ["objective parser", "LLM (optional)"]

    def run(self, ctx: Ctx, params: dict) -> dict:
        p = ctx.params
        obj = p.get("objective") or ""
        inferred = {"period": p.get("period") or strict_period(obj), "frameworks": p.get("frameworks")}
        if not inferred["frameworks"]:
            fw = [f for f, pat in (("BRSR", r"\bBRSR\b"), ("GRI", r"\bGRI\b"), ("IFRS_S2", r"IFRS|S2"), ("ESRS", r"ESRS|CSRD")) if re.search(pat, obj, re.I)]
            inferred["frameworks"] = fw or ["BRSR", "GRI", "IFRS_S2", "ESRS"]
        if llm.available() and obj:
            out = llm.complete("Extract JSON {\"company\":str|null,\"period\":str|null} from this ESG objective. JSON only.\n" + obj, workflow_id=ctx.workflow_id, agent=self.name, purpose="objective_parse", max_tokens=80)
            try:
                j = json.loads(re.search(r"\{.*\}", out or "", re.S).group(0))
                inferred["company"] = j.get("company")
                inferred["period"] = inferred["period"] or j.get("period")
            except Exception:  # noqa: BLE001
                pass
        docs = store.docs_in_scope({"document_ids": p.get("document_ids")})
        qids = p.get("questionnaire_ids") or []
        plan = []

        def add(id_, agent, why, deps=(), **pr):
            plan.append({"id": id_, "agent": agent, "params": pr, "depends_on": list(deps), "why": why})

        if docs:
            add("extract", "document_extraction", f"{len([d for d in docs if d['status'] != 'processed'])} document(s) to extract/OCR", document_ids=p.get("document_ids"))
        add("research", "research", "find evidence gaps vs frameworks/questionnaires", ["extract"] if docs else [], frameworks=inferred["frameworks"], questionnaire_ids=qids, period=inferred["period"], company=p.get("company"))
        if p.get("use_web") or p.get("urls"):
            if p.get("urls"):
                add("scrape", "web_scraping", "fetch provided URLs (robots.txt + rate limits)", ["research"], urls=p["urls"])
            else:
                add("search", "web_search", "search for evidence on the gaps", ["research"])
                add("scrape", "web_scraping", "fetch the best search results", ["search"], urls="$search.top_urls")
            add("extract_web", "document_extraction", "extract metrics from scraped pages", ["scrape"], only_web=True)
        add("index", "rag", "build hybrid index and detect duplicate evidence", ["extract_web" if (p.get("use_web") or p.get("urls")) else ("extract" if docs else "research")])
        add("calculate", "calculation", "conflict detection + deterministic emissions/intensity calculations", ["index"], period=inferred["period"])
        if qids:
            add("map", "esg_mapping", f"auto-fill {len(qids)} questionnaire(s) with evidence", ["calculate"], questionnaire_ids=qids, period=inferred["period"])
        add("comply", "compliance", "framework applicability, materiality, disclosure vs non-compliance", ["calculate"], frameworks=inferred["frameworks"])
        add("verify", "verification", "independent verification of answers", ["map"] if qids else ["comply"])
        add("report", "report_generation", "assemble report with lineage", ["verify", "comply"])
        return {"plan": plan, "inferred": inferred}


class Orchestrator(BaseAgent):
    name = "orchestrator"
    description = ("Autonomous controller: asks the Planner for a plan, dispatches tasks to the agents in the registry, passes outputs downstream, retries transient failures with back-off, "
                   "checkpoints every task so a failed workflow can RESUME from the failed step, and writes the audit trail.")
    input_schema = {"objective": "str", "params": "dict"}
    output_schema = {"status": "completed | failed", "tasks": "list"}
    tools = ["registry", "SQLite checkpoints"]

    def run(self, ctx: Ctx, params: dict) -> dict:  # run via execute()
        return {}


register(Orchestrator)
_threads: dict[str, threading.Thread] = {}


def create_workflow(objective: str, params: dict) -> str:
    wid = db.new_id("wf")
    db.insert("workflows", {"id": wid, "objective": objective, "status": "queued", "company": params.get("company"), "period": params.get("period"), "plan": None,
                            "state": {"outputs": {}, "inject": {}}, "created_at": db.now(), "updated_at": db.now(), "finished_at": None, "error": None, "params": params})
    db.audit(wid, "workflow", wid, "created", params.get("actor", "user"), {"objective": objective})
    return wid


def start(wid: str):
    t = threading.Thread(target=execute, args=(wid,), daemon=True)
    _threads[wid] = t
    t.start()


def _resolve(params, outputs):
    out = {}
    for k, v in params.items():
        if isinstance(v, str) and v.startswith("$"):
            tid, _, field = v[1:].partition(".")
            if tid == "search" and field == "top_urls":
                res = (outputs.get("search") or {}).get("results", [])
                v = [r["url"] for r in res[:config.WEB_MAX_PAGES]]
        out[k] = v
    return out


def execute(wid: str):
    wf = db.one("SELECT * FROM workflows WHERE id=?", (wid,))
    params = db.jload(wf["params"], {})
    state = db.jload(wf["state"], {"outputs": {}, "inject": {}})
    ctx = Ctx(wid, params, state)
    db.update("workflows", wid, {"status": "running", "error": None, "updated_at": db.now()})
    db.audit(wid, "workflow", wid, "started" if not state["outputs"] else "resumed", "orchestrator", {"completed_tasks": list(state["outputs"])})
    registry.set_status("orchestrator", "running")
    seq = (db.one("SELECT COALESCE(MAX(seq),0) s FROM agent_runs WHERE workflow_id=?", (wid,)) or {"s": 0})["s"]
    try:
        plan = db.jload(wf["plan"])
        if not plan:
            seq += 1
            out = _run_task(ctx, {"id": "plan", "agent": "planner", "params": {}, "depends_on": [], "why": "plan the workflow"}, seq)
            plan = out["plan"]
            db.update("workflows", wid, {"plan": plan})
            params["period"] = params.get("period") or out["inferred"].get("period")
            params["frameworks"] = out["inferred"].get("frameworks")
            ctx.params = params
            db.update("workflows", wid, {"params": params, "period": params.get("period")})
            state["outputs"]["plan"] = out
        for task in plan:
            if task["id"] in state["outputs"]:
                continue  # checkpointed: skip on resume
            seq += 1
            try:
                out = _run_task(ctx, task, seq)
            except AgentError as e:
                raise
            state["outputs"][task["id"]] = out
            if task["id"] in ("scrape",):
                ctx.params["document_ids"] = None
            db.update("workflows", wid, {"state": state, "updated_at": db.now()})
        # attach results
        db.update("workflows", wid, {"status": "completed", "finished_at": db.now(), "updated_at": db.now(), "state": state})
        db.audit(wid, "workflow", wid, "completed", "orchestrator")
    except Exception as e:  # noqa: BLE001
        db.update("workflows", wid, {"status": "failed", "error": f"{type(e).__name__}: {e}", "updated_at": db.now(), "state": state})
        db.audit(wid, "workflow", wid, "failed", "orchestrator", {"error": str(e)})
    finally:
        registry.set_status("orchestrator", "idle")


def _run_task(ctx: Ctx, task: dict, seq: int) -> dict:
    name = task["agent"]
    entry = registry.REGISTRY.get(name)
    if not entry:
        raise AgentError(f"agent '{name}' not registered")
    if not entry["enabled"]:
        raise AgentError(f"agent '{name}' is disabled in the registry")
    params = _resolve(task["params"], ctx.state["outputs"])
    last = None
    for attempt in range(1, config.MAX_AGENT_RETRIES + 2):
        rid = db.new_id("run")
        t0 = time.perf_counter()
        db.insert("agent_runs", {"id": rid, "workflow_id": ctx.workflow_id, "agent": name, "task": task["id"], "status": "running", "attempt": attempt, "input": params,
                                 "output": None, "error": None, "started_at": db.now(), "finished_at": None, "duration_ms": None, "seq": seq})
        ctx.current_run_id = rid
        registry.set_status(name, "running")
        try:
            inj = (ctx.params.get("inject_failure") or {})
            if inj.get("agent") == name:
                used = ctx.state["inject"].get(name, 0)
                if used < int(inj.get("times", 1)):
                    ctx.state["inject"][name] = used + 1
                    db.update("workflows", ctx.workflow_id, {"state": ctx.state})
                    raise AgentError(f"[injected fault {used + 1}/{inj.get('times', 1)}] simulated failure in '{name}' (chaos test)")
            out = entry["instance"].run(ctx, params)
            db.update("agent_runs", rid, {"status": "success", "output": out, "finished_at": db.now(), "duration_ms": round((time.perf_counter() - t0) * 1000, 2)})
            registry.set_status(name, "idle")
            return out
        except Exception as e:  # noqa: BLE001
            last = e
            db.update("agent_runs", rid, {"status": "failed", "error": f"{type(e).__name__}: {e}", "finished_at": db.now(), "duration_ms": round((time.perf_counter() - t0) * 1000, 2)})
            registry.set_status(name, "error", str(e))
            db.audit(ctx.workflow_id, "agent_run", rid, "failed", name, {"attempt": attempt, "error": str(e), "trace": traceback.format_exc()[-500:]})
            if attempt <= config.MAX_AGENT_RETRIES:
                time.sleep(0.3 * attempt)
    raise AgentError(f"task '{task['id']}' ({name}) failed after {config.MAX_AGENT_RETRIES + 1} attempts: {last}")
