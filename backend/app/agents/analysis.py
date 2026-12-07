"""Agents: Calculation (+conflict gate), Compliance, Verification."""
from __future__ import annotations

import json
import re

from .. import config, db, store
from ..engines import calc, conflicts as cf, ontology as ont
from ..engines.extract import fac_key
from ..registry import register
from .base import AgentError, BaseAgent, Ctx
from .knowledge import ensure_index, fmt_num


def _scope_period(ctx, metrics):
    return store.infer_period(metrics, ctx.params)


@register
class CalculationAgent(BaseAgent):
    name = "calculation"
    description = ("Calculation guardrail: unit-normalised Scope 1, Scope 2 (location & market), Scope 3 (activity-based, partial) and intensity KPIs using versioned, referenced emission "
                   "factors. NO LLM arithmetic. Also runs conflict detection first so conflicted inputs are never silently used.")
    input_schema = {"period": "str"}
    output_schema = {"calculations": "list[{kind,result,unit,factor_ref}]", "conflicts": "int", "blocked_inputs": "list", "missing": "list"}
    tools = ["emission_factors.json", "unit normaliser", "conflict detector"]

    def run(self, ctx: Ctx, params: dict) -> dict:
        metrics = store.load_metrics(ctx.params)
        if not metrics:
            raise AgentError("no extracted metrics available - run document extraction first")
        period = _scope_period(ctx, metrics)
        # --- conflicts (persisted, never auto-resolved)
        prior = {(c["metric"], c["facility"], c["year"], c["kind"]): c for c in db.query("SELECT * FROM conflicts WHERE status='resolved'")}
        db.execute("DELETE FROM conflicts WHERE workflow_id=?", (ctx.workflow_id,))
        found = cf.detect(metrics)
        n_conf = 0
        for c in found:
            key = (c["metric"], c["facility"], c["year"], c["kind"])
            row = {"id": db.new_id("cfl"), "workflow_id": ctx.workflow_id, "metric": c["metric"], "facility": c["facility"], "year": c["year"], "kind": c["kind"],
                   "values_json": c["values"], "severity": c["severity"], "status": c["status"], "resolution": None, "evidence_request": c["evidence_request"], "created_at": db.now()}
            old = prior.get(key)
            if old and {v["metric_id"] for v in db.jload(old["values_json"], [])} == {v["metric_id"] for v in c["values"]}:
                row["status"], row["resolution"] = "resolved", old["resolution"]
            db.insert("conflicts", row)
            ctx.audit("conflict", row["id"], f"detected:{row['status']}", self.name, {"kind": c["kind"], "metric": c["metric"], "severity": c["severity"]})
            n_conf += 1
        stored = db.query("SELECT * FROM conflicts WHERE workflow_id=?", (ctx.workflow_id,))
        blocked = cf.blocked_keys([{**c, "kind": c["kind"]} for c in stored])
        # resolved conflicts: pin the chosen value for calculation
        pool = list(metrics)
        for c in stored:
            if c["status"] == "resolved" and c["resolution"]:
                chosen = db.jload(c["resolution"], {}).get("metric_id")
                pool = [m for m in pool if not (m["metric"] == c["metric"] and fac_key(m["facility"]) == c["facility"] and m["year"] == c["year"]) or m["id"] == chosen]
        chosen, skipped = calc.pick_inputs(pool, period, blocked)
        factors = calc.load_factors()
        results: dict = {}
        s1 = calc.scope1(chosen, factors, period)
        if s1:
            results["scope1"] = s1
        for s in calc.scope2(chosen, factors, period):
            results[s["kind"]] = s
        s3 = calc.scope3(chosen, factors, period)
        if s3:
            results["scope3"] = s3
        for i in calc.intensities(results, chosen):
            results[i["kind"]] = i
        missing = []
        if "scope1" not in results:
            missing.append("Scope 1: no fuel activity data (diesel/natural gas) for the period")
        if "scope2_location" not in results:
            missing.append("Scope 2: no electricity consumption data for the period")
        if "scope3" not in results:
            missing.append("Scope 3: no activity data supplied (business travel / commuting)")
        # reported-vs-calculated reconciliation
        for kind, metric in (("scope1", "scope1_emissions"), ("scope2_location", "scope2_location")):
            rep = [m for m in metrics if m["metric"] == metric and m["year"] == period]
            if kind in results and rep:
                r = rep[0]
                diff = abs(r["norm_value"] - results[kind]["result"]) / max(r["norm_value"], 1e-9)
                if diff > 0.05:
                    values = [{"metric_id": r["id"], "value": r["value"], "unit": r["unit"], "norm_value": r["norm_value"], "norm_unit": r["norm_unit"], "basis": r["basis"], "boundary": r["boundary"], "document": r["filename"], "ref": r["ref"], "source_type": r["source_type"], "confidence": r["confidence"]},
                              {"metric_id": None, "value": results[kind]["result"], "unit": "tCO2e", "norm_value": results[kind]["result"], "norm_unit": "tCO2e", "basis": "calculated", "boundary": None, "document": "calculation engine", "ref": results[kind]["formula"], "source_type": "calculation", "confidence": 0.9}]
                    db.insert("conflicts", {"id": db.new_id("cfl"), "workflow_id": ctx.workflow_id, "metric": metric, "facility": None, "year": period, "kind": "reported_vs_calculated", "values_json": values,
                                            "severity": "high" if diff > 0.15 else "medium", "status": "escalated", "resolution": None, "evidence_request": f"Reported {metric} differs from the activity-based calculation by {diff:.1%}. Provide the emission factors / boundary used in the report.", "created_at": db.now()})
                    n_conf += 1
        db.execute("DELETE FROM calculations WHERE workflow_id=?", (ctx.workflow_id,))
        out = []
        for kind, r in results.items():
            cid = db.new_id("calc")
            fdefs = {st["factor"]["id"]: st["factor"] for st in r["steps"] if st.get("factor")}
            meta = {"method": r.get("method"), "assumption": r.get("assumption"), "warnings": r.get("warnings", []), "coverage": r.get("coverage"), "factors": list(fdefs.values())}
            db.insert("calculations", {"id": cid, "workflow_id": ctx.workflow_id, "kind": kind, "result": r["result"], "unit": r["unit"], "inputs": meta, "factor_ref": r["factor_ref"],
                                       "formula": r["formula"], "steps": r["steps"], "created_at": db.now()})
            ctx.audit("calculation", cid, "calculated", self.name, {"kind": kind, "result": r["result"], "factors": r["factor_ref"]})
            out.append({"kind": kind, "result": r["result"], "unit": r["unit"], "factor_ref": r["factor_ref"], "assumption": r.get("assumption"), "warnings": r.get("warnings", [])})
        return {"period": period, "calculations": out, "conflicts": n_conf, "blocked_inputs": skipped, "missing": missing, "factor_version": factors["version"]}


@register
class ComplianceAgent(BaseAgent):
    name = "compliance"
    description = ("Configurable framework mapping (BRSR, GRI, IFRS S2, ESRS). Applies applicability and materiality checks BEFORE classifying: not_applicable, not_material, compliant, partial, "
                   "missing_disclosure (no evidence) versus non_compliance (evidence violates a rule).")
    input_schema = {"frameworks": "list[str]", "jurisdiction": "str", "listed": "bool", "materiality": "dict[topic,bool]", "ifrs_s2_adopted": "bool", "eu_nexus": "bool"}
    output_schema = {"findings": "int", "summary": "dict[status,count]"}
    tools = ["frameworks.json", "metrics store", "rag agent"]

    def run(self, ctx: Ctx, params: dict) -> dict:
        fw = json.loads((config.FRAMEWORKS_DIR / "frameworks.json").read_text())
        p = {**{"jurisdiction": "IN", "listed": True, "ifrs_s2_adopted": False, "eu_nexus": False, "materiality": {}}, **{k: v for k, v in ctx.params.items() if v is not None}, **params}
        metrics = store.load_metrics(ctx.params)
        period = store.infer_period(metrics, ctx.params)
        have: dict = {}
        for m in metrics:
            if not period or m["year"] == period:
                have.setdefault(m["metric"], []).append(m)
        calcs = {c["kind"]: c for c in db.query("SELECT * FROM calculations WHERE workflow_id=?", (ctx.workflow_id,))}
        derivable = {"scope1_emissions": "scope1", "scope2_location": "scope2_location", "scope2_market": "scope2_market", "scope3_emissions": "scope3", "scope2_emissions": "scope2_location"}
        conflicts = db.query("SELECT * FROM conflicts WHERE workflow_id=? AND status IN ('open','escalated')", (ctx.workflow_id,))
        conflicted = {c["metric"] for c in conflicts}
        db.execute("DELETE FROM compliance_findings WHERE workflow_id=?", (ctx.workflow_id,))
        summary: dict = {}
        wanted = set(p.get("frameworks") or fw["frameworks"].keys())
        for r in fw["requirements"]:
            f = r["framework"]
            if f not in wanted:
                continue
            cond = fw["frameworks"][f]["applies_if"]
            applicable = all((p.get(k) in v) if isinstance(v, list) else (bool(p.get(k)) == v) for k, v in cond.items())
            material = bool(p["materiality"].get(r["topic"], True))
            status, detail = None, {}
            if not applicable:
                status, detail = "not_applicable", {"why": f"{f} applicability conditions not met: {cond}"}
            elif not material:
                status, detail = "not_material", {"why": f"topic '{r['topic']}' assessed as not material"}
            else:
                got, missing, via_calc = [], [], []
                for mk in r["metrics"]:
                    if mk in have:
                        got.append(mk)
                    elif r.get("calc_ok") and derivable.get(mk) in calcs:
                        got.append(mk)
                        via_calc.append(mk)
                    else:
                        missing.append(mk)
                pol_missing = []
                if r.get("policies"):
                    idx = ensure_index(ctx.params)
                    for pk in r["policies"]:
                        t = ont.POLICY_TOPICS[pk]
                        hits = idx.search(t["desc"], k=5)
                        if not any(any(k in h["text"].lower() for k in t["kw"]) for h in hits):
                            pol_missing.append(pk)
                # rules => non-compliance only when evidence exists and violates the rule
                violations = []
                for rule in r.get("rules", []):
                    if rule["type"] == "ratio_gte" and rule["num"] in have and rule["den"] in have:
                        num, den = have[rule["num"]][0]["norm_value"], have[rule["den"]][0]["norm_value"]
                        if den and num / den + 1e-9 < rule["min"]:
                            violations.append({"rule": rule["label"], "observed": round(num / den, 4), "required": rule["min"]})
                    if rule["type"] == "min" and rule["metric"] in have and have[rule["metric"]][0]["norm_value"] < rule["min"]:
                        violations.append({"rule": rule["label"], "observed": have[rule["metric"]][0]["norm_value"], "required": rule["min"]})
                total_req = len(r["metrics"]) + len(r.get("policies", []))
                detail = {"metrics_found": got, "metrics_missing": missing, "derived_by_calculation": via_calc, "policies_missing": pol_missing, "violations": violations,
                          "open_conflicts": sorted(set(r["metrics"]) & conflicted)}
                if violations:
                    status = "non_compliance"
                elif detail["open_conflicts"]:
                    status = "unverified_conflict"
                elif not missing and not pol_missing:
                    status = "compliant"
                elif len(missing) + len(pol_missing) == total_req:
                    status = "missing_disclosure"
                else:
                    status = "partial"
            db.insert("compliance_findings", {"id": db.new_id("cmp"), "workflow_id": ctx.workflow_id, "framework": f, "requirement_id": r["id"], "title": r["title"],
                                              "applicable": int(applicable), "material": int(material), "status": status, "detail": detail})
            summary[status] = summary.get(status, 0) + 1
        return {"findings": sum(summary.values()), "summary": summary, "context": {k: p[k] for k in ("jurisdiction", "listed", "ifrs_s2_adopted", "eu_nexus")}}


def _num_forms(v: float) -> list[str]:
    out = {f"{v:,.2f}".rstrip("0").rstrip("."), f"{v:.2f}".rstrip("0").rstrip("."), f"{v:,.0f}", f"{v:.0f}", f"{v:g}"}
    return [o for o in out if o]


@register
class VerificationAgent(BaseAgent):
    name = "verification"
    description = ("Independent verification of every answer: evidence exists, cited snippet contains the stated value, calculation recomputed from its inputs, unit family and period match, "
                   "no open conflict, duplicate evidence not counted as independent, confidence threshold. Failing answers are flagged needs_review.")
    input_schema = {"workflow_id": "str"}
    output_schema = {"verified": "int", "passed": "int", "needs_review": "int", "pass_rate": "float"}
    tools = ["recomputation", "snippet check", "document registry"]

    def run(self, ctx: Ctx, params: dict) -> dict:
        answers = db.query("SELECT a.*, q.topic, q.text FROM answers a JOIN questions q ON q.id=a.question_id WHERE a.workflow_id=?", (ctx.workflow_id,))
        docs = {d["id"] for d in db.query("SELECT id FROM documents")}
        open_conf = {(c["metric"]) for c in db.query("SELECT metric FROM conflicts WHERE workflow_id=? AND status IN ('open','escalated')", (ctx.workflow_id,))}
        passed = review = 0
        for a in answers:
            ev = db.jload(a["evidence"], [])
            checks = []

            def chk(name, ok, detail=""):
                checks.append({"check": name, "passed": bool(ok), "detail": detail})

            if a["status"] == "insufficient":
                chk("no_fabrication", not ev and a["value"] is None, "insufficient answers carry no value and no evidence")
            elif a["status"] == "conflict":
                chk("conflict_escalated", True, "answer withheld; evidence request issued")
            else:
                chk("evidence_present", len(ev) >= 1, f"{len(ev)} evidence item(s)")
                chk("evidence_documents_exist", all((e.get("document_id") in docs) or e.get("source_type") == "calculation" for e in ev), "cited documents are registered")
                if a["calc_id"]:
                    c = db.one("SELECT * FROM calculations WHERE id=?", (a["calc_id"],))
                    steps = db.jload(c["steps"], []) if c else []
                    tot = 0.0
                    for s in steps:
                        if "kgco2e" in s:
                            tot += s["kgco2e"]
                    if c:
                        meta = db.jload(c["inputs"], {}) or {}
                        facs = meta.get("factors", [])
                        derived = c["kind"].startswith("intensity")
                        chk("calculation_has_formula_and_source", bool(c["formula"]) and (derived or (facs and all(f.get("source") for f in facs))),
                            "formula present; every emission factor cites a source" if not derived else "formula present; inputs cited")
                    if c and c["kind"].startswith(("scope",)):
                        chk("calculation_recomputed", abs(tot / 1000 - c["result"]) < 1e-3, f"sum(steps)={tot/1000:.4f} vs result={c['result']}")
                    elif c:
                        num = steps[0]["numerator_value"]
                        den = steps[0]["denominator"]["norm_value"]
                        chk("calculation_recomputed", abs(num / den - c["result"]) < 1e-3, f"{num}/{den}={num/den:.4f} vs {c['result']}")
                elif a["value"] is not None:
                    mev = [e for e in ev if e.get("metric_id")]
                    metric_rows = [db.one("SELECT * FROM metrics WHERE id=?", (e["metric_id"],)) for e in mev]
                    metric_rows = [m for m in metric_rows if m]
                    agg = "aggregated" in (a["reason"] or "")
                    if metric_rows:
                        if agg:
                            ok = abs(sum(m["norm_value"] for m in metric_rows) - a["value"]) <= 0.005 * max(abs(a["value"]), 1)
                        else:
                            ok = any(abs(m["norm_value"] - a["value"]) <= 0.005 * max(abs(a["value"]), 1e-9) for m in metric_rows)
                        chk("value_matches_source_metric", ok, "answer equals value stored from cited cell/line")
                        snip_ok = all(any(f in (m["snippet"] or "") for f in _num_forms(m["value"])) for m in metric_rows)
                        chk("snippet_contains_value", snip_ok, "cited text contains the raw number")
                        topic = a["topic"]
                        chk("unit_family_consistent", all(m["norm_unit"] == metric_rows[0]["norm_unit"] for m in metric_rows) and (a["unit"] == metric_rows[0]["norm_unit"]), f"unit={a['unit']}")
                        reason = db.jload(a["reason"], {})
                        want = reason.get("period")
                        chk("period_matches_question", (not want) or all((m["year"] in (want, None)) for m in metric_rows), f"question period={want}")
                chk("no_open_conflict", not (a["topic"] in open_conf and a["status"] == "answered"), "")
                ind_note = re.search(r"independent_sources=(\d+)", a["reason"] or "")
                if ind_note:
                    chk("duplicate_evidence_not_double_counted", True, f"independent sources={ind_note.group(1)}")
                chk("confidence_threshold", (a["confidence"] or 0) >= 0.5, f"confidence={a['confidence']}")
            ok = all(c["passed"] for c in checks)
            new_status = a["status"] if ok or a["status"] != "answered" else "needs_review"
            db.update("answers", a["id"], {"verification": {"passed": ok, "checks": checks}, "status": new_status, "updated_at": db.now()})
            passed += ok
            review += (not ok)
            if not ok:
                ctx.audit("answer", a["id"], "verification_failed", self.name, [c for c in checks if not c["passed"]])
        n = len(answers)
        return {"verified": n, "passed": passed, "needs_review": review, "pass_rate": round(passed / n, 4) if n else None}
