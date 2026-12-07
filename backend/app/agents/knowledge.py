"""Agents: Research, RAG, ESG Mapping."""
from __future__ import annotations

import json
import re

from .. import config, db, llm, store
from ..engines import ontology as ont
from ..engines import retrieval
from ..engines.extract import fac_key
from ..engines.mapping import classify_question
from ..engines.questionnaire import parse as parse_q
from ..registry import register
from .base import AgentError, BaseAgent, Ctx

_INDEX: dict = {"idx": None, "sig": None}
ADDITIVE = {"total_employees", "female_employees", "training_hours", "electricity_consumption", "renewable_electricity", "diesel_consumption",
            "natural_gas_consumption", "water_withdrawal", "water_consumption", "water_discharge", "waste_generated", "waste_recycled",
            "hazardous_waste", "total_energy_consumption", "production_volume", "revenue", "fatalities", "data_breaches"}


def ensure_index(params: dict | None = None, force=False) -> retrieval.Index:
    chunks = store.load_chunks(params or {})
    sig = (len(chunks), max((c["id"] for c in chunks), default=""))
    if force or _INDEX["idx"] is None or _INDEX["sig"] != sig:
        _INDEX["idx"], _INDEX["sig"] = retrieval.Index(chunks), sig
    return _INDEX["idx"]


@register
class ResearchAgent(BaseAgent):
    name = "research"
    description = "Evidence-gap analysis: compares the metrics required by the objective (frameworks + questionnaire) with what the uploaded documents already cover, and drafts web-research queries only for real gaps."
    input_schema = {"frameworks": "list[str]", "questionnaire_ids": "list[str]", "period": "str", "company": "str"}
    output_schema = {"needed": "list[str]", "covered": "list[str]", "gaps": "list[str]", "queries": "list[str]", "strategy": "str"}
    tools = ["frameworks.json", "question classifier"]

    def run(self, ctx: Ctx, params: dict) -> dict:
        fw = json.loads((config.FRAMEWORKS_DIR / "frameworks.json").read_text())
        wanted = set(params.get("frameworks") or [])
        needed = set()
        for r in fw["requirements"]:
            if not wanted or r["framework"] in wanted:
                needed.update(r["metrics"])
        for qid in params.get("questionnaire_ids") or []:
            for q in db.query("SELECT text FROM questions WHERE questionnaire_id=?", (qid,)):
                c = classify_question(q["text"])["concept"]
                if c in ont.METRICS:
                    needed.add(c)
        have = {m["metric"] for m in store.load_metrics(ctx.params) if (not params.get("period") or m["year"] == params["period"])}
        calc_derivable = {"scope1_emissions", "scope2_location", "scope2_market", "scope2_emissions"} if {"diesel_consumption", "electricity_consumption"} & have else set()
        covered = sorted(needed & (have | calc_derivable))
        gaps = sorted(needed - have - calc_derivable)
        co, per = params.get("company") or "", params.get("period") or ""
        queries = [f"{co} {ont.METRICS[g]['label']} {per} sustainability report".strip() for g in gaps[:6]]
        if llm.available() and gaps:
            extra = llm.complete("List up to 2 short web search queries (one per line, no numbering) to find public evidence for these missing ESG metrics for " f"{co} {per}: {', '.join(gaps[:6])}",
                                 workflow_id=ctx.workflow_id, agent=self.name, purpose="query_expansion", max_tokens=150)
            if extra:
                queries += [l.strip() for l in extra.splitlines() if l.strip()][:2]
        return {"needed": sorted(needed), "covered": covered, "gaps": gaps, "queries": queries,
                "strategy": "documents-sufficient" if not gaps else "web-research-recommended"}


@register
class RAGAgent(BaseAgent):
    name = "rag"
    description = ("Hybrid retrieval (BM25 + ontology-aware semantic similarity) with period/company/facility filters; labels primary vs secondary evidence and detects "
                   "near-duplicate text so copies are never counted as independent confirmation.")
    input_schema = {"action": "index | retrieve", "query": "str", "period": "str", "company": "str", "facility": "str", "k": "int"}
    output_schema = {"index": "{chunks,duplicates,primary,secondary}", "results": "list[chunk+scores]", "independent_sources": "int"}
    tools = ["BM25", "TF-IDF + concept expansion", "shingle-Jaccard dedupe"]

    def run(self, ctx: Ctx, params: dict) -> dict:
        action = params.get("action", "index")
        if action == "retrieve":
            idx = ensure_index(ctx.params)
            res = idx.search(params["query"], k=params.get("k", 5), period=params.get("period"), company=params.get("company"), facility=params.get("facility"))
            return {"results": res, "independent_sources": retrieval.independent_sources(res)}
        chunks = store.load_chunks(ctx.params)
        retrieval.mark_duplicates(chunks)
        for c in chunks:
            db.update("chunks", c["id"], {"dup_of": c["dup_of"], "text_hash": c["text_hash"]})
        ensure_index(ctx.params, force=True)
        return {"index": {"chunks": len(chunks), "duplicates": sum(1 for c in chunks if c["dup_of"]),
                          "primary": sum(1 for c in chunks if c["source_type"] == "primary"), "secondary": sum(1 for c in chunks if c["source_type"] != "primary")}}


def fmt_num(v: float) -> str:
    return f"{v:,.4f}".rstrip("0").rstrip(".") if abs(v) < 1000 else f"{v:,.2f}".rstrip("0").rstrip(".")


@register
class ESGMappingAgent(BaseAgent):
    name = "esg_mapping"
    description = ("Semantic mapping of questionnaire items (any layout, 300-1000+ questions, no fixed column names or wording) to ESG concepts, then evidence-grounded auto-fill. "
                   "Conflicting metrics are never auto-answered; missing evidence yields 'insufficient information', never a guess.")
    input_schema = {"questionnaire_ids": "list[str]", "period": "str"}
    output_schema = {"questions": "int", "answered": "int", "conflict": "int", "insufficient": "int"}
    tools = ["ontology classifier", "rag agent", "metrics store", "calculation store", "LLM (optional, summarisation/fallback)"]

    def run(self, ctx: Ctx, params: dict) -> dict:
        qids = params.get("questionnaire_ids") or []
        metrics = store.load_metrics(ctx.params)
        period = store.infer_period(metrics, {"period": params.get("period")})
        facilities = sorted({fac_key(m["facility"]) for m in metrics if fac_key(m["facility"])})
        conflicts = db.query("SELECT * FROM conflicts WHERE workflow_id=?", (ctx.workflow_id,))
        calcs = {c["kind"]: c for c in db.query("SELECT * FROM calculations WHERE workflow_id=?", (ctx.workflow_id,))}
        totals = {"questions": 0, "answered": 0, "conflict": 0, "insufficient": 0}
        for qid in qids:
            qs = db.query("SELECT * FROM questions WHERE questionnaire_id=? ORDER BY idx", (qid,))
            for q in qs:
                cl = classify_question(q["text"], facilities, period)
                if cl["period"] == "PREVIOUS":
                    cl["period"] = store.previous_period(period)
                if cl["concept"] is None and llm.available():
                    cl = self._llm_fallback(ctx, q["text"], cl)
                ans = self._answer(ctx, q, cl, metrics, conflicts, calcs)
                db.update("questions", q["id"], {"topic": cl["concept"], "pillar": cl["pillar"], "qtype": cl["qtype"], "expected_unit": None})
                db.execute("DELETE FROM answers WHERE question_id=? AND workflow_id=?", (q["id"], ctx.workflow_id))
                db.insert("answers", {"id": db.new_id("ans"), "question_id": q["id"], "workflow_id": ctx.workflow_id, "status": ans["status"], "answer": ans["answer"],
                                      "value": ans.get("value"), "unit": ans.get("unit"), "confidence": ans.get("confidence"), "evidence": ans.get("evidence", []),
                                      "calc_id": ans.get("calc_id"), "agent_run_id": ctx.current_run_id, "verification": None, "approval_status": "pending",
                                      "reason": json.dumps({"concept": cl["concept"], "score": cl["score"], "period": cl["period"], "facility": cl["facility"], "alternatives": cl["alternatives"], "note": ans.get("note")}),
                                      "updated_at": db.now()})
                totals["questions"] += 1
                totals[ans["status"] if ans["status"] in totals else "answered"] += 1
        return totals

    # ------------------------------------------------------------------
    def _llm_fallback(self, ctx, text, cl):
        keys = list(ont.METRICS) + list(ont.POLICY_TOPICS)
        out = llm.complete(f"Choose the single best ESG concept key for this question, or NONE. Keys: {', '.join(keys)}\nQuestion: {text}\nAnswer with the key only.",
                           workflow_id=ctx.workflow_id, agent=self.name, purpose="concept_fallback", max_tokens=20)
        k = (out or "").strip().split()[0] if out else ""
        if k in keys:
            meta = ont.METRICS.get(k) or ont.POLICY_TOPICS.get(k)
            cl.update(concept=k, score=0.6, pillar=meta["pillar"], label=meta["label"])
        return cl

    def _evidence_from_metric(self, m, idx_hits):
        return {"document_id": m["document_id"], "document": m["filename"], "ref": m["ref"], "snippet": m["snippet"], "source_type": m["source_type"],
                "confidence": m["confidence"], "year": m["year"], "facility": m["facility"], "metric_id": m["id"], "dup_of": None}

    def _answer(self, ctx, q, cl, metrics, conflicts, calcs) -> dict:
        concept, period, fac = cl["concept"], cl["period"], cl["facility"]
        insufficient = {"status": "insufficient", "answer": "Insufficient information in the uploaded evidence to answer this question. This is treated as a missing disclosure, not a confirmed 'No'.", "confidence": 0.0, "evidence": []}
        if not concept or cl["score"] < config.AUTOFILL_MIN_SCORE:
            r = ctx.call_agent(self.name, "rag", {"action": "retrieve", "query": q["text"], "period": period, "k": 1})
            out = dict(insufficient)
            out["note"] = "no ESG concept recognised"
            if r["results"]:
                c = r["results"][0]
                out["note"] += f"; closest chunk (not used as evidence): {c['filename']} {c['ref']} score {c['score']}"
            return out
        # ---- calculated / intensity concepts
        if concept.startswith("intensity_") or (concept in ("scope1_emissions", "scope2_location", "scope2_market", "scope3_emissions") and not [m for m in metrics if m["metric"] == concept and (not period or m["year"] == period)]):
            kind = {"scope1_emissions": "scope1", "scope3_emissions": "scope3"}.get(concept, concept)
            c = calcs.get(kind)
            if not c:
                out = dict(insufficient)
                out["note"] = f"{kind} could not be calculated: required activity data not found"
                return out
            steps = db.jload(c["steps"], [])
            ev = []
            for s in steps:
                inp = s.get("input") or s.get("denominator")
                if inp:
                    mm = next((m for m in metrics if m["id"] == inp["metric_id"]), None)
                    if mm:
                        ev.append(self._evidence_from_metric(mm, None))
            ev.append({"document_id": None, "document": "Emission factor " + ", ".join(db.jload(c["factor_ref"], [])), "ref": "emission_factors.json", "snippet": c["formula"], "source_type": "calculation", "confidence": 0.9, "dup_of": None})
            conf = round(min([e["confidence"] for e in ev if e.get("metric_id")] or [0.8]) * 0.97, 3)
            meta = db.jload(c["inputs"], {}) or {}
            fsrc = "; ".join(f"{f['id']} = {f['kgco2e_per_unit']} kgCO2e/{f['unit']} [{f['source'][:90]}...]" for f in meta.get("factors", []))
            label = {"scope2_location": "Scope 2, LOCATION-based", "scope2_market": "Scope 2, MARKET-based", "scope3": "Scope 3 (PARTIAL)"}.get(kind, "")
            warn = (" WARNING: " + " ".join(meta.get("warnings") or [])) if meta.get("warnings") else ""
            return {"status": "answered", "answer": f"{fmt_num(c['result'])} {c['unit']}" + (f" ({label})" if label else "") + f". Formula: {c['formula']}. Factors: {fsrc or 'n/a (ratio of calculated values)'}.{warn}", "value": c["result"], "unit": c["unit"],
                    "confidence": conf, "evidence": ev, "calc_id": c["id"], "note": "derived by Calculation agent, not by an LLM"}
        # ---- numeric metrics
        if concept in ont.METRICS:
            rows = [m for m in metrics if m["metric"] == concept and (not period or m["year"] == period or m["year"] is None)]
            if fac:
                rows = [m for m in rows if fac_key(m["facility"]) == fac]
            if not rows:
                out = dict(insufficient)
                return out
            groups: dict = {}
            for m in rows:
                groups.setdefault(fac_key(m["facility"]), []).append(m)
            # conflicts
            for cf in conflicts:
                if cf["metric"] == concept and (not fac or cf["facility"] == fac) and cf["status"] in ("open", "escalated") and (not period or cf["year"] == period) and not cf["kind"].startswith("reported_vs") and (fac or cf["facility"] is None or len(groups) == 1 or True):
                    vals = db.jload(cf["values_json"], [])
                    txt = " vs ".join(f"{v['value']:,} {v['unit']} ({v['document']}, {v['ref']}, {v['basis']})" for v in vals[:3])
                    return {"status": "conflict", "answer": f"CONFLICT - not auto-answered. Conflicting values: {txt}. Evidence requested: {cf['evidence_request']}", "confidence": 0.0,
                            "evidence": [{"document_id": None, "document": v["document"], "ref": v["ref"], "snippet": f"{v['value']} {v['unit']}", "source_type": v["source_type"], "confidence": v["confidence"], "dup_of": None, "metric_id": v["metric_id"]} for v in vals],
                            "note": f"conflict {cf['id']} ({cf['kind']})"}
            # resolved conflict -> use chosen
            for cf in conflicts:
                if cf["metric"] == concept and cf["status"] == "resolved" and cf["resolution"]:
                    chosen = db.jload(cf["resolution"], {}).get("metric_id")
                    pick = next((m for m in rows if m["id"] == chosen), None)
                    if pick:
                        rows = [pick]
                        groups = {fac_key(pick["facility"]): [pick]}
            fam = ont.METRICS[concept]["family"]
            if len(groups) > 1 and not fac:  # facility-level only: aggregate if additive
                if concept in ADDITIVE:
                    parts = [sorted(g, key=lambda r: (r["source_type"] != "primary", -r["confidence"]))[0] for g in groups.values()]
                    total = sum(p["norm_value"] for p in parts)
                    ev = [self._evidence_from_metric(p, None) for p in parts]
                    return {"status": "answered", "answer": f"{fmt_num(total)} {parts[0]['norm_unit']} (sum of {len(parts)} facilities: " + ", ".join(f"{p['facility']} {fmt_num(p['norm_value'])}" for p in parts) + ")",
                            "value": total, "unit": parts[0]["norm_unit"], "confidence": round(min(p["confidence"] for p in parts) * min(1, cl["score"]), 3), "evidence": ev, "note": "aggregated across facilities"}
                out = dict(insufficient)
                out["note"] = "metric is facility-specific and not additive; specify a facility"
                return out
            best_group = next(iter(groups.values()))
            best_group.sort(key=lambda r: (r["source_type"] != "primary", -r["confidence"]))
            m = best_group[0]
            # corroboration via hybrid retrieval (duplicates not counted)
            hits = ctx.call_agent(self.name, "rag", {"action": "retrieve", "query": q["text"], "period": period, "facility": fac, "k": 4})["results"]
            ev = [self._evidence_from_metric(m, hits)]
            for other in best_group[1:]:
                if abs(other["norm_value"] - m["norm_value"]) <= 0.005 * max(abs(m["norm_value"]), 1e-9):
                    ev.append(self._evidence_from_metric(other, hits))
            for h in hits[:2]:
                if h["document_id"] != m["document_id"] and not any(e["ref"] == h["ref"] and e["document_id"] == h["document_id"] for e in ev):
                    ev.append({"document_id": h["document_id"], "document": h["filename"], "ref": h["ref"], "snippet": h["text"][:300], "source_type": h["source_type"], "confidence": None, "dup_of": h["dup_of"], "retrieval_score": h["score"]})
            ind = retrieval.independent_sources([e for e in ev if e.get("document_id")])
            conf = min(0.99, m["confidence"] * min(1.0, cl["score"]) * (1 + 0.03 * max(0, ind - 1)))
            unit = m["norm_unit"]
            val = m["norm_value"]
            raw = f"{fmt_num(m['value'])} {m['unit']}"
            plain = fam in ("count", "rate", "percent")
            shown = "" if unit in ("count",) else ("per million hours" if (unit == "rate" and m["unit"] not in ("rate", "")) else ("" if unit == "rate" else unit))
            if unit == "rate":
                shown = m["unit"] if m["unit"] not in ("rate", "") else ""
            ans = f"{fmt_num(val)}{(' ' + shown) if shown else ''}" + (f" (reported as {raw})" if (m["unit"] != unit and not plain) else "") + (f" - {m['year']}" if m["year"] else "") + (f", {m['facility']}" if m["facility"] else "")
            if m["basis"] == "estimated":
                ans += " [ESTIMATED value]"
            return {"status": "answered", "answer": ans, "value": val, "unit": unit, "confidence": round(conf, 3), "evidence": ev, "note": f"independent_sources={ind}"}
        # ---- policy / qualitative
        topic = ont.POLICY_TOPICS[concept]
        r = ctx.call_agent(self.name, "rag", {"action": "retrieve", "query": q["text"] + " " + topic["desc"] + " " + " ".join(topic["kw"]), "period": None, "k": 8})
        kws = [k.lower() for k in topic["kw"]]
        good = [h for h in r["results"] if any(k in h["text"].lower() for k in kws)]
        if not good:
            out = dict(insufficient)
            out["note"] = f"no document text mentions: {', '.join(topic['kw'][:4])}"
            return out
        sents = []
        for h in good[:3]:
            for s in re.split(r"(?<=[.!?])\s+", h["text"]):
                if any(k in s.lower() for k in kws):
                    sents.append((s.strip(), h))
        top = sents[0][1]
        ev = [{"document_id": h["document_id"], "document": h["filename"], "ref": h["ref"], "snippet": s[:300], "source_type": h["source_type"], "confidence": None, "dup_of": h["dup_of"], "retrieval_score": h["score"]} for s, h in sents[:3]]
        quoted = " ".join(s for s, _ in sents[:2])
        text = quoted
        if llm.available() and cl["qtype"] == "descriptive":
            t2 = llm.complete(f"Using ONLY these excerpts, answer the question in 2 sentences. If they do not answer it, reply INSUFFICIENT.\nQuestion: {q['text']}\nExcerpts: {quoted}",
                              workflow_id=ctx.workflow_id, agent=self.name, purpose="grounded_summary", max_tokens=200)
            if t2 and "INSUFFICIENT" not in t2.upper():
                text = t2.strip()
        answer = ("Yes. " if cl["qtype"] == "yes_no" else "") + text
        ind = retrieval.independent_sources([e for e in ev])
        return {"status": "answered", "answer": answer, "confidence": round(min(0.95, 0.6 + 0.35 * min(1.0, top["score"]) + 0.02 * (ind - 1)), 3), "evidence": ev, "note": f"independent_sources={ind}"}
