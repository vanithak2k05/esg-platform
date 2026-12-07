"""FastAPI application: REST API + (optionally) the built React dashboard."""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config, db, registry, store
from .agents import analysis, control, ingest, knowledge, report  # noqa: F401  (register agents)
from .engines import questionnaire as qeng

db.init_db()
app = FastAPI(title="ESG Sustainability Intelligence Platform", version="1.0.0",
              description="Autonomous multi-agent ESG platform: extraction, questionnaire auto-fill, calculations, conflicts, compliance, audit lineage.")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
EXPORT_DIR = config.DATA_DIR / "exports"
EXPORT_DIR.mkdir(exist_ok=True)
ALLOWED = {".pdf", ".docx", ".xlsx", ".xlsm", ".csv", ".txt", ".md", ".html", ".htm", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}


def auth(x_api_key: str | None = Header(default=None)):
    if config.API_KEY and x_api_key != config.API_KEY:
        raise HTTPException(401, "invalid or missing X-API-Key")


API = dict(dependencies=[Depends(auth)])


@app.get("/api/health")
def health():
    return {"status": "ok", "agents": len(registry.REGISTRY), "llm_enabled": bool(config.ANTHROPIC_API_KEY), "auth_required": bool(config.API_KEY)}


# ------------------------------------------------------------------ documents
@app.post("/api/documents", **API)
async def upload_documents(files: list[UploadFile] = File(...), source_type: str = Form("primary"), company: str = Form(""), period: str = Form("")):
    if source_type not in ("primary", "secondary"):
        raise HTTPException(400, "source_type must be primary|secondary")
    out = []
    for f in files:
        ext = Path(f.filename).suffix.lower()
        if ext not in ALLOWED:
            raise HTTPException(400, f"unsupported file type {ext}")
        data = await f.read()
        h = hashlib.sha256(data).hexdigest()
        dup = db.one("SELECT id, filename FROM documents WHERE content_hash=?", (h,))
        if dup:
            out.append({"id": dup["id"], "filename": f.filename, "duplicate_of": dup["filename"], "status": "duplicate-skipped"})
            continue
        did = db.new_id("doc")
        safe = "".join(ch if ch.isalnum() or ch in "._- " else "_" for ch in Path(f.filename).name)
        path = config.UPLOAD_DIR / f"{did}_{safe}"
        path.write_bytes(data)
        db.insert("documents", {"id": did, "filename": Path(f.filename).name, "path": str(path), "kind": None, "company": company or None, "period": period or None,
                                "source_type": source_type, "url": None, "retrieved_at": None, "content_hash": h, "status": "uploaded", "pages": None, "uploaded_at": db.now(), "meta": None})
        db.audit(None, "document", did, "uploaded", "user", {"filename": f.filename, "sha256": h, "source_type": source_type})
        out.append({"id": did, "filename": f.filename, "status": "uploaded"})
    return out


@app.get("/api/documents", **API)
def list_documents():
    rows = db.query("SELECT d.*, (SELECT COUNT(*) FROM metrics m WHERE m.document_id=d.id) n_metrics, (SELECT COUNT(*) FROM chunks c WHERE c.document_id=d.id) n_chunks FROM documents d ORDER BY uploaded_at DESC")
    for r in rows:
        r["meta"] = db.jload(r["meta"], {})
    return rows


@app.delete("/api/documents/{doc_id}", **API)
def delete_document(doc_id: str):
    d = db.one("SELECT * FROM documents WHERE id=?", (doc_id,))
    if not d:
        raise HTTPException(404)
    for t in ("metrics", "chunks"):
        db.execute(f"DELETE FROM {t} WHERE document_id=?", (doc_id,))
    db.execute("DELETE FROM documents WHERE id=?", (doc_id,))
    Path(d["path"]).unlink(missing_ok=True)
    db.audit(None, "document", doc_id, "deleted", "user")
    return {"deleted": doc_id}


@app.get("/api/documents/{doc_id}/file", **API)
def download_document(doc_id: str):
    d = db.one("SELECT * FROM documents WHERE id=?", (doc_id,))
    if not d:
        raise HTTPException(404)
    return FileResponse(d["path"], filename=d["filename"])


@app.get("/api/metrics", **API)
def list_metrics(pillar: str | None = None, document_id: str | None = None, metric: str | None = None):
    sql = "SELECT m.*, d.filename, d.source_type FROM metrics m JOIN documents d ON d.id=m.document_id WHERE 1=1"
    p: list = []
    for col, v in (("m.pillar", pillar), ("m.document_id", document_id), ("m.metric", metric)):
        if v:
            sql += f" AND {col}=?"
            p.append(v)
    return db.query(sql + " ORDER BY m.pillar, m.metric, m.year", tuple(p))


# ------------------------------------------------------------------ questionnaires
@app.post("/api/questionnaires", **API)
async def upload_questionnaire(file: UploadFile = File(...)):
    ext = Path(file.filename).suffix.lower()
    if ext not in {".xlsx", ".xlsm", ".csv", ".docx", ".pdf", ".txt", ".md"}:
        raise HTTPException(400, f"unsupported questionnaire type {ext}")
    qid = db.new_id("qn")
    path = config.UPLOAD_DIR / f"{qid}_{Path(file.filename).name}"
    path.write_bytes(await file.read())
    parsed = qeng.parse(path)
    if not parsed["questions"]:
        path.unlink(missing_ok=True)
        raise HTTPException(422, "no questions detected in this file")
    db.insert("questionnaires", {"id": qid, "filename": Path(file.filename).name, "uploaded_at": db.now(), "n_questions": len(parsed["questions"])})
    with db.conn() as c:
        for i, q in enumerate(parsed["questions"]):
            c.execute("INSERT INTO questions (id,questionnaire_id,idx,text,sheet,cell,topic,pillar,expected_unit,qtype) VALUES (?,?,?,?,?,?,?,?,?,?)",
                      (db.new_id("q"), qid, i, q["text"], json.dumps({"sheet": q["sheet"], "row": q["row"], "qcol": q["qcol"], "acol": q["acol"]}), q["cell"], None, None, None, None))
    db.audit(None, "questionnaire", qid, "uploaded", "user", {"filename": file.filename, "questions": len(parsed["questions"]), "layout": parsed["layout"]})
    return {"id": qid, "filename": file.filename, "n_questions": len(parsed["questions"]), "layout": parsed["layout"]}


@app.get("/api/questionnaires", **API)
def list_questionnaires():
    return db.query("SELECT * FROM questionnaires ORDER BY uploaded_at DESC")


@app.get("/api/questionnaires/{qid}/answers", **API)
def questionnaire_answers(qid: str, workflow_id: str | None = None):
    wf = workflow_id or (db.one("SELECT a.workflow_id w FROM answers a JOIN questions q ON q.id=a.question_id WHERE q.questionnaire_id=? ORDER BY a.updated_at DESC LIMIT 1", (qid,)) or {}).get("w")
    rows = db.query("SELECT q.id question_id, q.idx, q.text, q.cell, q.pillar, q.topic, q.qtype, a.id answer_id, a.status, a.answer, a.value, a.unit, a.confidence, a.evidence, a.verification, a.approval_status, a.reason, a.calc_id, a.workflow_id "
                    "FROM questions q LEFT JOIN answers a ON a.question_id=q.id AND a.workflow_id=? WHERE q.questionnaire_id=? ORDER BY q.idx", (wf, qid))
    for r in rows:
        r["evidence"] = db.jload(r["evidence"], [])
        r["verification"] = db.jload(r["verification"], None)
        r["reason"] = db.jload(r["reason"], {})
    return {"workflow_id": wf, "answers": rows}


@app.get("/api/questionnaires/{qid}/export", **API)
def export_questionnaire(qid: str, workflow_id: str | None = None):
    qn = db.one("SELECT * FROM questionnaires WHERE id=?", (qid,))
    if not qn:
        raise HTTPException(404)
    src = next(config.UPLOAD_DIR.glob(f"{qid}_*"))
    data = questionnaire_answers(qid, workflow_id)["answers"]
    rows = []
    for a in data:
        loc = json.loads(db.one("SELECT sheet FROM questions WHERE id=?", (a["question_id"],))["sheet"])
        src_txt = "; ".join(f"{e.get('document')} [{e.get('ref')}]" for e in a["evidence"][:3]) or ("see evidence request" if a["status"] == "conflict" else "no evidence")
        rows.append({**loc, "question": a["text"], "answer": a["answer"] or "Not processed", "source": src_txt, "confidence": a["confidence"], "status": a["status"] or "unprocessed"})
    out = qeng.export(src, EXPORT_DIR / f"filled_{qn['filename']}", rows)
    return FileResponse(out, filename=f"filled_{out.name.split('filled_')[-1]}")


class Decision(BaseModel):
    actor: str = "reviewer"
    comment: str = ""
    override_answer: str | None = None


def _decide(answer_id: str, action: str, d: Decision):
    a = db.one("SELECT * FROM answers WHERE id=?", (answer_id,))
    if not a:
        raise HTTPException(404)
    if action == "reject" and not d.comment:
        raise HTTPException(422, "a comment is required to reject")
    fields = {"approval_status": "approved" if action == "approve" else "rejected", "updated_at": db.now()}
    if d.override_answer:
        fields["answer"] = d.override_answer
    db.update("answers", answer_id, fields)
    db.insert("approvals", {"id": db.new_id("apr"), "target_type": "answer", "target_id": answer_id, "action": action, "actor": d.actor, "comment": d.comment, "at": db.now()})
    db.audit(a["workflow_id"], "answer", answer_id, action, d.actor, {"comment": d.comment, "override": bool(d.override_answer)})
    return {"answer_id": answer_id, "approval_status": fields["approval_status"]}


@app.post("/api/answers/{answer_id}/approve", **API)
def approve(answer_id: str, d: Decision):
    return _decide(answer_id, "approve", d)


@app.post("/api/answers/{answer_id}/reject", **API)
def reject(answer_id: str, d: Decision):
    return _decide(answer_id, "reject", d)


@app.get("/api/answers/{answer_id}/lineage", **API)
def lineage(answer_id: str):
    a = db.one("SELECT a.*, q.text, q.sheet, q.cell, qn.filename qfile FROM answers a JOIN questions q ON q.id=a.question_id JOIN questionnaires qn ON qn.id=q.questionnaire_id WHERE a.id=?", (answer_id,))
    if not a:
        raise HTTPException(404)
    ev = db.jload(a["evidence"], [])
    run = db.one("SELECT id, agent, task, status, attempt, started_at, duration_ms FROM agent_runs WHERE id=?", (a["agent_run_id"],))
    docs = [db.one("SELECT id, filename, source_type, url, retrieved_at, content_hash FROM documents WHERE id=?", (e["document_id"],)) for e in ev if e.get("document_id")]
    calc = db.one("SELECT * FROM calculations WHERE id=?", (a["calc_id"],)) if a["calc_id"] else None
    if calc:
        calc["steps"] = db.jload(calc["steps"], [])
    return {"question": {"text": a["text"], "questionnaire": a["qfile"], "cell": a["cell"]}, "agent_task": run, "evidence": ev,
            "documents": [d for i, d in enumerate(docs) if d and d["id"] not in {x["id"] for x in docs[:i] if x}], "calculation": calc,
            "verification": db.jload(a["verification"]), "approvals": db.query("SELECT * FROM approvals WHERE target_id=? ORDER BY at", (answer_id,)),
            "audit": db.query("SELECT * FROM audit_events WHERE entity_id=? ORDER BY at", (answer_id,)), "answer": {"text": a["answer"], "status": a["status"], "confidence": a["confidence"], "approval_status": a["approval_status"]}}


# ------------------------------------------------------------------ workflows
class WorkflowIn(BaseModel):
    objective: str
    company: str | None = None
    period: str | None = None
    document_ids: list[str] | None = None
    questionnaire_ids: list[str] = []
    urls: list[str] = []
    use_web: bool = False
    frameworks: list[str] | None = None
    jurisdiction: str = "IN"
    listed: bool = True
    ifrs_s2_adopted: bool = False
    eu_nexus: bool = False
    materiality: dict[str, bool] = {}
    inject_failure: dict | None = None  # chaos testing: {"agent": "calculation", "times": 3}
    force_reextract: bool = False


@app.post("/api/workflows", **API)
def create_workflow(w: WorkflowIn):
    params = w.model_dump()
    if not store.docs_in_scope(params) and not w.urls:
        raise HTTPException(422, "upload at least one document or provide URLs before running a workflow")
    wid = control.create_workflow(w.objective, params)
    control.start(wid)
    return {"id": wid, "status": "queued"}


@app.post("/api/workflows/{wid}/resume", **API)
def resume(wid: str):
    wf = db.one("SELECT * FROM workflows WHERE id=?", (wid,))
    if not wf:
        raise HTTPException(404)
    if wf["status"] == "running":
        raise HTTPException(409, "workflow is running")
    control.start(wid)
    return {"id": wid, "status": "resuming"}


def _wf_view(wf: dict) -> dict:
    wf["plan"] = db.jload(wf["plan"], [])
    wf["params"] = db.jload(wf["params"], {})
    st = db.jload(wf["state"], {"outputs": {}})
    wf["completed_tasks"] = list(st.get("outputs", {}))
    wf.pop("state", None)
    return wf


@app.get("/api/workflows", **API)
def list_workflows():
    rows = db.query("SELECT * FROM workflows ORDER BY created_at DESC")
    return [_wf_view(r) for r in rows]


@app.get("/api/workflows/{wid}", **API)
def get_workflow(wid: str):
    wf = db.one("SELECT * FROM workflows WHERE id=?", (wid,))
    if not wf:
        raise HTTPException(404)
    wf = _wf_view(wf)
    runs = db.query("SELECT * FROM agent_runs WHERE workflow_id=? ORDER BY seq, started_at", (wid,))
    for r in runs:
        r["input"], r["output"] = db.jload(r["input"]), db.jload(r["output"])
    wf["runs"] = runs
    wf["llm"] = db.query("SELECT * FROM llm_calls WHERE workflow_id=? ORDER BY at", (wid,))
    wf["tools"] = db.query("SELECT * FROM tool_calls WHERE workflow_id=? ORDER BY at", (wid,))
    wf["cost_usd"] = round(sum(x["cost_usd"] or 0 for x in wf["llm"]), 6)
    return wf


@app.get("/api/workflows/{wid}/results", **API)
def workflow_results(wid: str):
    from .agents.report import collect
    return collect(wid)


@app.get("/api/workflows/{wid}/report.{fmt}", **API)
def workflow_report(wid: str, fmt: str):
    if fmt not in ("html", "pdf", "json"):
        raise HTTPException(400)
    p = config.DATA_DIR / "reports" / f"{wid}.{fmt}"
    if not p.exists():
        raise HTTPException(404, "report not generated yet (workflow must complete)")
    return FileResponse(p, filename=f"esg_report_{wid}.{fmt}")


# ------------------------------------------------------------------ registry / monitoring / conflicts / audit
@app.get("/api/agents", **API)
def agents():
    return registry.describe()


@app.post("/api/agents/{name}/enabled", **API)
def set_enabled(name: str, enabled: bool):
    if name not in registry.REGISTRY:
        raise HTTPException(404)
    registry.REGISTRY[name]["enabled"] = enabled
    db.audit(None, "agent", name, "enabled" if enabled else "disabled", "user")
    return {"name": name, "enabled": enabled}


@app.get("/api/monitoring", **API)
def monitoring(workflow_id: str | None = None):
    w, p = ("WHERE workflow_id=?", (workflow_id,)) if workflow_id else ("", ())
    runs = db.query(f"SELECT agent, COUNT(*) runs, SUM(status='failed') failures, AVG(duration_ms) avg_ms, MAX(duration_ms) max_ms FROM agent_runs {w} GROUP BY agent", p)
    llm = db.query(f"SELECT COUNT(*) calls, COALESCE(SUM(tokens_in),0) tokens_in, COALESCE(SUM(tokens_out),0) tokens_out, COALESCE(SUM(cost_usd),0) cost_usd, AVG(latency_ms) avg_latency_ms, SUM(status!='ok') errors FROM llm_calls {w}", p)[0]
    tools = db.query(f"SELECT tool, COUNT(*) calls, SUM(status!='ok') errors, AVG(latency_ms) avg_ms FROM tool_calls {w} GROUP BY tool", p)
    errors = db.query(f"SELECT agent, task, attempt, error, started_at, workflow_id FROM agent_runs {w + ' AND' if w else 'WHERE'} status='failed' ORDER BY started_at DESC LIMIT 30", p)
    wf = db.query("SELECT status, COUNT(*) n FROM workflows GROUP BY status")
    return {"agents": runs, "llm": llm, "tools": tools, "errors": errors, "workflows": wf, "llm_enabled": bool(config.ANTHROPIC_API_KEY)}


@app.get("/api/conflicts", **API)
def conflicts(workflow_id: str | None = None):
    rows = db.query("SELECT * FROM conflicts " + ("WHERE workflow_id=? " if workflow_id else "") + "ORDER BY created_at DESC", (workflow_id,) if workflow_id else ())
    for r in rows:
        r["values"] = db.jload(r.pop("values_json"), [])
        r["resolution"] = db.jload(r["resolution"])
    return rows


class Resolve(BaseModel):
    metric_id: str
    actor: str = "reviewer"
    comment: str


@app.post("/api/conflicts/{cid}/resolve", **API)
def resolve_conflict(cid: str, r: Resolve):
    c = db.one("SELECT * FROM conflicts WHERE id=?", (cid,))
    if not c:
        raise HTTPException(404)
    vals = db.jload(c["values_json"], [])
    if r.metric_id not in {v["metric_id"] for v in vals}:
        raise HTTPException(422, "metric_id is not one of the conflicting values")
    if not r.comment.strip():
        raise HTTPException(422, "a justification comment is required")
    db.update("conflicts", cid, {"status": "resolved", "resolution": {"metric_id": r.metric_id, "actor": r.actor, "comment": r.comment, "at": db.now()}})
    db.insert("approvals", {"id": db.new_id("apr"), "target_type": "conflict", "target_id": cid, "action": "resolve", "actor": r.actor, "comment": r.comment, "at": db.now()})
    db.audit(c["workflow_id"], "conflict", cid, "resolved", r.actor, {"chosen_metric": r.metric_id, "comment": r.comment})
    return {"id": cid, "status": "resolved"}


@app.get("/api/audit", **API)
def audit_log(workflow_id: str | None = None, limit: int = 200):
    return db.query("SELECT * FROM audit_events " + ("WHERE workflow_id=? " if workflow_id else "") + "ORDER BY at DESC LIMIT ?", ((workflow_id, limit) if workflow_id else (limit,)))


@app.get("/api/summary", **API)
def summary():
    pil = db.query("SELECT pillar, COUNT(*) n FROM metrics GROUP BY pillar")
    return {"documents": db.one("SELECT COUNT(*) n FROM documents")["n"], "metrics": db.one("SELECT COUNT(*) n FROM metrics")["n"], "pillars": pil,
            "workflows": db.one("SELECT COUNT(*) n FROM workflows")["n"], "open_conflicts": db.one("SELECT COUNT(*) n FROM conflicts WHERE status IN ('open','escalated')")["n"]}


@app.get("/api/eval/latest", **API)
def eval_latest():
    return store.latest_eval()


# ------------------------------------------------------------------ frontend
_dist = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if _dist.exists():
    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = _dist / path
        return FileResponse(f if f.is_file() else _dist / "index.html")
