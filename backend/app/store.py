"""Persistence helpers shared by agents and API."""
from __future__ import annotations

import json
from . import db
from .engines import retrieval
from .engines.extract import fac_key


def save_extraction(doc_id: str, res: dict, source_type: str, kind: str, workflow_id: str | None) -> dict:
    with db.conn() as c:
        c.execute("DELETE FROM metrics WHERE document_id=?", (doc_id,))
        c.execute("DELETE FROM chunks WHERE document_id=?", (doc_id,))
    meta = res["meta"]
    for s in res["segments"]:
        db.insert("chunks", {"id": db.new_id("chk"), "document_id": doc_id, "ref": s["ref"], "text": s["text"], "facility": s.get("facility"),
                             "period": s.get("period"), "company": s.get("company"), "source_type": source_type, "dup_of": None, "text_hash": retrieval.text_hash(s["text"])})
    for m in res["metrics"]:
        db.insert("metrics", {"id": db.new_id("met"), "document_id": doc_id, "chunk_id": None, "metric": m["metric"], "pillar": m["pillar"], "value": m["value"],
                              "unit": m["unit"], "norm_value": m["norm_value"], "norm_unit": m["norm_unit"], "year": m["year"], "facility": m["facility"],
                              "ref": m["ref"], "confidence": m["confidence"], "basis": m["basis"], "boundary": m["boundary"], "snippet": m["snippet"], "workflow_id": workflow_id})
    db.update("documents", doc_id, {"status": "processed", "pages": meta["pages"], "company": meta.get("company"), "period": meta.get("period"),
                                    "kind": kind, "meta": json.dumps({k: v for k, v in meta.items() if k not in ("company", "period")})})
    return {"chunks": len(res["segments"]), "metrics": len(res["metrics"])}


def classify_kind(filename: str, meta: dict, n_metrics: int) -> str:
    f = filename.lower()
    if meta.get("ocr_used"):
        return "scanned_record"
    if f.endswith((".xlsx", ".xlsm", ".csv")):
        return "data_workbook"
    if re.search(r"press|news|release|blog", f):
        return "press_release"
    if re.search(r"invoice|bill|receipt|fuel", f):
        return "invoice_or_record"
    if re.search(r"policy|code", f):
        return "policy"
    if re.search(r"report|brsr|gri|sustainab|esg", f):
        return "sustainability_report"
    return "document"


import re  # noqa: E402  (kept at bottom: used by classify_kind)


def docs_in_scope(params: dict) -> list[dict]:
    ids = params.get("document_ids")
    if ids:
        q = ",".join("?" * len(ids))
        return db.query(f"SELECT * FROM documents WHERE id IN ({q})", tuple(ids))
    return db.query("SELECT * FROM documents")


def load_metrics(params: dict) -> list[dict]:
    docs = {d["id"]: d for d in docs_in_scope(params)}
    if not docs:
        return []
    q = ",".join("?" * len(docs))
    rows = db.query(f"SELECT * FROM metrics WHERE document_id IN ({q})", tuple(docs))
    for r in rows:
        d = docs[r["document_id"]]
        r["filename"] = d["filename"]
        r["source_type"] = d["source_type"]
        r["company"] = d["company"]
    return rows


def load_chunks(params: dict) -> list[dict]:
    docs = {d["id"]: d for d in docs_in_scope(params)}
    if not docs:
        return []
    q = ",".join("?" * len(docs))
    rows = db.query(f"SELECT * FROM chunks WHERE document_id IN ({q})", tuple(docs))
    for r in rows:
        r["filename"] = docs[r["document_id"]]["filename"]
        r["url"] = docs[r["document_id"]]["url"]
    return rows


def infer_period(metrics: list[dict], params: dict) -> str | None:
    if params.get("period"):
        return params["period"]
    from collections import Counter
    c = Counter(m["year"] for m in metrics if m["year"])
    if not c:
        return None
    # latest FY label that has meaningful coverage
    top = [y for y, n in c.items() if n >= max(2, 0.3 * max(c.values()))]
    return sorted(top)[-1] if top else c.most_common(1)[0][0]


def previous_period(p: str | None) -> str | None:
    import re as _re
    if not p:
        return None
    m = _re.match(r"FY(\d{4})-(\d{2})$", p)
    if m:
        a = int(m.group(1)) - 1
        return f"FY{a}-{(a + 1) % 100:02d}"
    m = _re.match(r"FY(\d{4})$", p)
    return f"FY{int(m.group(1)) - 1}" if m else None


def latest_eval() -> dict | None:
    """Latest MEASURED evaluation: DB row if present, else the committed eval/results/latest.json."""
    import json as _j
    from pathlib import Path
    r = db.one("SELECT * FROM eval_runs ORDER BY at DESC LIMIT 1")
    if r:
        return {"at": r["at"], **_j.loads(r["result"])}
    f = Path(__file__).resolve().parent.parent.parent / "eval" / "results" / "latest.json"
    if f.exists():
        d = _j.loads(f.read_text())
        return {"at": d.get("generated_utc"), **d}
    return None
