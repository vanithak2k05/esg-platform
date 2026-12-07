"""Conflict detection across period, boundary, unit and actual-vs-estimated.
The platform NEVER silently picks one value: every conflict is persisted, an evidence request is
drafted and high-severity conflicts are escalated for human resolution."""
from __future__ import annotations

from collections import defaultdict

from .extract import fac_key

TOL = 0.005  # 0.5% relative tolerance for 'same value'
_UNIT_RATIOS = (10, 100, 1000, 3.6, 0.0036, 3600, 1e6)


def _close(a, b):
    d = max(abs(a), abs(b))
    return d == 0 or abs(a - b) / d <= TOL


def _cluster(rows):
    clusters = []
    for r in rows:
        for c in clusters:
            if _close(c[0]["norm_value"], r["norm_value"]):
                c.append(r)
                break
        else:
            clusters.append([r])
    return clusters


def _is_unit_ratio(a, b):
    if a == 0 or b == 0:
        return False
    r = max(a, b) / min(a, b)
    return any(abs(r - u) / u < 0.02 for u in _UNIT_RATIOS)


def detect(metrics: list[dict]) -> list[dict]:
    """metrics rows need: id, metric, year, facility, norm_value, norm_unit, value, unit, basis, boundary, ref, filename, source_type"""
    groups = defaultdict(list)
    for m in metrics:
        groups[(m["metric"], fac_key(m["facility"]), m["year"])].append(m)
    found = []
    for (metric, fk, year), rows in groups.items():
        cl = _cluster(rows)
        if len(cl) > 1:
            reps = [c[0] for c in cl]
            bases = {r["basis"] for r in reps}
            bounds = {r["boundary"] for r in reps if r["boundary"]}
            vals = sorted(r["norm_value"] for r in reps)
            if len(bases) > 1:
                kind = "basis_mismatch (actual vs estimated)"
            elif len(bounds) > 1:
                kind = "boundary_mismatch (consolidated vs standalone)"
            elif any(_is_unit_ratio(vals[i], vals[j]) for i in range(len(vals)) for j in range(i + 1, len(vals))):
                kind = "unit_mismatch_suspected"
            else:
                kind = "value_mismatch"
            spread = (vals[-1] - vals[0]) / vals[-1] if vals[-1] else 0
            sev = "high" if spread > 0.10 or "unit" in kind else ("medium" if spread > 0.02 else "low")
            found.append(_pack(metric, fk, year, kind, cl, sev, spread))
    # company-level vs sum-of-facilities (aggregation / boundary) check
    by_my = defaultdict(lambda: {"company": [], "fac": defaultdict(list)})
    for m in metrics:
        fk = fac_key(m["facility"])
        (by_my[(m["metric"], m["year"])]["fac"][fk] if fk else by_my[(m["metric"], m["year"])]["company"]).append(m)
    for (metric, year), d in by_my.items():
        if d["company"] and d["fac"] and metric not in ("ltifr", "female_employee_pct"):
            tot = sum(rows[0]["norm_value"] for rows in d["fac"].values())
            comp = d["company"][0]
            if not _close(tot, comp["norm_value"]):
                sp = abs(tot - comp["norm_value"]) / max(tot, comp["norm_value"])
                cl = [[comp], [r for rows in d["fac"].values() for r in rows[:1]]]
                found.append(_pack(metric, None, year, "aggregation_mismatch (company total vs sum of facilities)", cl,
                                   "high" if sp > 0.1 else "medium", sp, agg=(comp["norm_value"], tot)))
    return found


def _pack(metric, fk, year, kind, clusters, sev, spread, agg=None):
    values = []
    for c in clusters:
        for r in c:
            values.append({"metric_id": r["id"], "value": r["value"], "unit": r["unit"], "norm_value": r["norm_value"], "norm_unit": r["norm_unit"],
                           "basis": r["basis"], "boundary": r["boundary"], "document": r.get("filename"), "ref": r["ref"],
                           "source_type": r.get("source_type", "primary"), "confidence": r["confidence"]})
    desc = "; ".join(f"{v['value']:,} {v['unit']} ({v['basis']}, {v['document']} {v['ref']})" for v in values[:4])
    req = (f"Reconcile {metric}{' for ' + fk if fk else ''} {year or ''}: {desc}. Please confirm which figure is final and "
           f"state the reporting period, boundary, unit and whether the figure is actual or estimated, or supply the missing supporting document.")
    return {"metric": metric, "facility": fk, "year": year, "kind": kind, "values": values, "severity": sev, "spread": round(spread, 4),
            "evidence_request": req, "status": "escalated" if sev == "high" else "open"}


def blocked_keys(conflicts: list[dict]) -> set[tuple]:
    return {(c["metric"], c["facility"], c["year"]) for c in conflicts if c["status"] in ("open", "escalated") and not str(c["kind"]).startswith("aggregation")}
