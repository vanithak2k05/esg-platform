"""Deterministic GHG / intensity calculation guardrail. NO LLM is involved anywhere in this file.

Every result carries: formula, per-step inputs with source refs, the emission factor id/version/source.
"""
from __future__ import annotations

import json
from collections import defaultdict

from .. import config
from .extract import fac_key


def load_factors() -> dict:
    return json.loads((config.FACTORS_DIR / "emission_factors.json").read_text())


def factor_for(activity: str, factors: dict, region="IN", period: str | None = None):
    """Exact fiscal-year match wins; otherwise the most recent factor is used and the caller must warn."""
    cands = [f for f in factors["factors"] if f["activity"] == activity and f.get("region", region) == region]
    if not cands:
        return None
    exact = [f for f in cands if period and f.get("fiscal_year") == period]
    return (exact or sorted(cands, key=lambda f: f.get("fiscal_year", "")))[-1]


def _fsrc(f):
    return {k: f.get(k) for k in ("id", "kgco2e_per_unit", "unit", "source", "source_url", "version", "verification", "verified", "fiscal_year")}


def _warn(f, period):
    if f.get("fiscal_year") and period and f["fiscal_year"] != period:
        return f"factor {f['id']} is for {f['fiscal_year']} but the reporting period is {period}; result is indicative"
    return None


def _fval(f):
    return f["kgco2e_per_unit"]


def pick_inputs(metrics: list[dict], period: str, blocked: set[tuple]) -> tuple[dict, list[dict]]:
    """Choose one value per (metric, facility) for `period`, skipping conflicted groups.
    Identical values from several documents count once. Returns ({(metric, fac): row}, skipped)."""
    groups = defaultdict(list)
    for m in metrics:
        if m["year"] == period:
            groups[(m["metric"], fac_key(m["facility"]))].append(m)
    chosen, skipped = {}, []
    for key, rows in groups.items():
        if (key[0], key[1], period) in blocked:
            skipped.append({"metric": key[0], "facility": key[1], "reason": "open conflict - not used until resolved"})
            continue
        rows.sort(key=lambda r: (r.get("source_type") != "primary", -(r.get("confidence") or 0)))
        chosen[key] = rows[0]
    # avoid double counting company-level rows when facility rows exist
    for (metric, fk) in list(chosen):
        if fk is None and any(k[0] == metric and k[1] is not None for k in chosen):
            skipped.append({"metric": metric, "facility": None, "reason": "company-level row ignored: facility-level rows exist (no double counting)"})
            del chosen[(metric, fk)]
    return chosen, skipped


def _ref(m):
    return {"metric_id": m["id"], "document_id": m["document_id"], "ref": m["ref"], "value": m["value"], "unit": m["unit"],
            "norm_value": m["norm_value"], "norm_unit": m["norm_unit"], "facility": m["facility"]}


def scope1(chosen, factors, period=None):
    steps, total = [], 0.0
    for (metric, fk), m in sorted(chosen.items(), key=lambda x: (x[0][0], str(x[0][1]))):
        f = factor_for(metric, factors, period=period)
        if not f or f["scope"] != 1:
            continue
        kg = m["norm_value"] * _fval(f)
        total += kg
        steps.append({"activity": metric, "facility": m["facility"], "input": _ref(m), "factor": _fsrc(f),
                      "kgco2e": round(kg, 3), "formula": f"{m['norm_value']:,.2f} {f['unit']} x {_fval(f)} kgCO2e/{f['unit']}"})
    if not steps:
        return None
    warns = [w for w in {_warn(factor_for(s["activity"], factors, period=period), period) for s in steps} if w]
    return {"kind": "scope1", "result": round(total / 1000, 4), "unit": "tCO2e", "steps": steps, "formula": "Scope 1 = sum(fuel quantity x emission factor in kgCO2e/unit) / 1000",
            "factor_ref": sorted({s["factor"]["id"] for s in steps}), "method": "activity-based (stationary/mobile combustion)", "warnings": warns}


def scope2(chosen, factors, period=None):
    ef = factor_for("electricity_consumption", factors, period=period)
    if not ef:
        return []
    out = []
    steps, loc = [], 0.0
    mk_steps, mk = [], 0.0
    have_renew = any(k[0] == "renewable_electricity" for k in chosen)
    for (metric, fk), m in sorted(chosen.items(), key=lambda x: str(x[0])):
        if metric != "electricity_consumption":
            continue
        kwh = m["norm_value"]
        loc += kwh * _fval(ef)
        steps.append({"facility": m["facility"], "input": _ref(m), "factor": _fsrc(ef),
                      "kgco2e": round(kwh * _fval(ef), 3), "formula": f"{kwh:,.0f} kWh x {_fval(ef)} kgCO2e/kWh"})
        r = chosen.get(("renewable_electricity", fk))
        rk = min(r["norm_value"], kwh) if r else 0.0
        net = kwh - rk
        mk += net * _fval(ef)
        mk_steps.append({"facility": m["facility"], "input": _ref(m), "renewable_instruments": _ref(r) if r else None,
                         "net_kwh": net, "factor": steps[-1]["factor"], "kgco2e": round(net * _fval(ef), 3),
                         "formula": f"({kwh:,.0f} - {rk:,.0f}) kWh x {_fval(ef)} kgCO2e/kWh"})
    if not steps:
        return []
    w = _warn(ef, period)
    out.append({"kind": "scope2_location", "result": round(loc / 1000, 4), "unit": "tCO2e", "steps": steps,
                "formula": "Scope 2 (LOCATION-based) = sum(purchased electricity kWh x grid-average emission factor) / 1000",
                "factor_ref": [ef["id"]], "method": "GHG Protocol Scope 2 Guidance - location-based: average emissions intensity of the grid where consumption occurs",
                "warnings": [w] if w else []})
    out.append({"kind": "scope2_market", "result": round(mk / 1000, 4), "unit": "tCO2e", "steps": mk_steps,
                "formula": "Scope 2 (MARKET-based) = sum((purchased electricity - kWh covered by contractual instruments) x residual-mix factor) / 1000",
                "factor_ref": [ef["id"]], "method": "GHG Protocol Scope 2 Guidance - market-based: emissions from the electricity the company has chosen (contractual instruments such as RECs / PPAs / supplier-specific)",
                "assumption": "No India residual-mix or supplier-specific factor is bundled, so the grid average is used for the uncovered remainder; this overstates precision. Renewable kWh are assumed to be contractually claimed (REC/PPA/on-site) and included in electricity consumption." + ("" if have_renew else " No renewable instruments found, so market-based equals location-based."),
                "warnings": [w] if w else []})
    return out


def scope3(chosen, factors, period=None):
    steps, total = [], 0.0
    for (metric, fk), m in chosen.items():
        f = factor_for(metric, factors, period=period)
        if not f or f["scope"] != 3:
            continue
        kg = m["norm_value"] * _fval(f)
        total += kg
        steps.append({"activity": metric, "category": f.get("scope3_category"), "input": _ref(m), "factor": _fsrc(f), "kgco2e": round(kg, 3)})
    if not steps:
        return None
    return {"kind": "scope3", "result": round(total / 1000, 4), "unit": "tCO2e", "steps": steps,
            "formula": "Scope 3 (PARTIAL) = sum(activity x emission factor) / 1000 over categories with supplied activity data",
            "factor_ref": sorted({s["factor"]["id"] for s in steps}), "method": "activity-based, categories 3.6 and 3.7 only",
            "assumption": "PARTIAL: NOT a complete Scope 3 inventory. See coverage for the 13 unsupported categories.", "coverage": scope3_coverage(factors, {s["activity"] for s in steps})}


def scope3_coverage(factors: dict, used: set) -> dict:
    cats = factors.get("scope3_categories", [])
    return {"calculated": [c["id"] + " " + c["name"] for c in cats if c.get("metrics") and set(c["metrics"]) & used],
            "supported_but_no_data": [c["id"] + " " + c["name"] for c in cats if c.get("metrics") and not (set(c["metrics"]) & used)],
            "unsupported": [{"category": c["id"] + " " + c["name"], "needs": c["needs"]} for c in cats if c["status"] == "unsupported"]}


def intensities(calcs: dict, chosen):
    out = []
    if "scope1" not in calcs or "scope2_location" not in calcs:
        return out
    gross = calcs["scope1"]["result"] + calcs["scope2_location"]["result"]
    rev = chosen.get(("revenue", None)) or next((v for k, v in chosen.items() if k[0] == "revenue"), None)
    prod = chosen.get(("production_volume", None)) or next((v for k, v in chosen.items() if k[0] == "production_volume"), None)
    emp = chosen.get(("total_employees", None)) or next((v for k, v in chosen.items() if k[0] == "total_employees"), None)
    for kind, denom, unit in (("intensity_revenue", rev, "tCO2e per INR crore"), ("intensity_production", prod, "tCO2e per tonne produced"),
                              ("intensity_employee", emp, "tCO2e per employee")):
        if denom and denom["norm_value"]:
            out.append({"kind": kind, "result": round(gross / denom["norm_value"], 4), "unit": unit,
                        "steps": [{"numerator": "scope1 + scope2_location", "numerator_value": round(gross, 4), "denominator": _ref(denom)}],
                        "formula": f"Intensity = (Scope 1 + Scope 2 location-based tCO2e) / {denom['metric']} ({denom['norm_unit']})", "factor_ref": calcs["scope1"]["factor_ref"] + calcs["scope2_location"]["factor_ref"],
                        "method": "ratio of calculated gross emissions to reported business metric"})
    return out
