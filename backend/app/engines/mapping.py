"""Semantic question mapping: free-text question -> ESG concept, independent of exact wording."""
from __future__ import annotations

import re

from . import ontology as ont
from .extract import fac_key, norm_year, strict_period
from .retrieval import norm_text, stem, toks

_YES_START = re.compile(r"^\s*(does|do|did|is|are|was|were|has|have|had|can|will)\b", re.I)
_DESC_START = re.compile(r"^\s*(describe|explain|outline|elaborate|provide details|discuss|detail)\b", re.I)
_SINGLE_OK = {"headcount", "revenue", "turnover", "ltifr", "fatalit", "hsd", "workforce"}
_QTY_CUE = re.compile(r"\b(number of|how many|how much|volume|quantity|amount|instances|count of|cases|total|tonnes?|hours|per million)\b", re.I)
_STOP2 = set("provide report state indicate give quantity amount volume count figure level".split())


def _qtokens(q):
    return {t for t in toks(q) if t not in _STOP2}


def _phrase_score(question: str, qset: set[str], phrase: str) -> float:
    nq = " " + norm_text(question) + " "
    np_ = norm_text(phrase)
    if f" {np_} " in nq:
        return 1.0 + min(len(np_) / 100, 0.3)
    pt = [stem(t) for t in ont.tokens(phrase)]
    if len(pt) >= 2 and all(t in qset for t in pt):
        return 0.9 + min(len(np_) / 200, 0.1)
    if len(pt) == 1 and pt[0] in _SINGLE_OK and pt[0] in qset:
        return 0.85
    return 0.0


def classify_question(q: str, known_facilities: list[str] | None = None, default_period: str | None = None) -> dict:
    qset = _qtokens(q)
    scores: dict[str, float] = {}
    for key, d in ont.METRICS.items():
        s = max((_phrase_score(q, qset, p) for p in d["syn"]), default=0.0)
        if s == 0.0:  # fallback: fraction of the *question's* content words found in the metric description
            dt = set(toks(d["desc"] + " " + d["label"]))
            hit = len(qset & dt)
            cover = hit / max(1, len(qset))
            if hit >= 2 and cover >= 0.75:
                s = 0.35 + 0.3 * cover
        if s:
            scores[key] = s
    for key, d in ont.POLICY_TOPICS.items():
        s = max((_phrase_score(q, qset, p) for p in d["kw"]), default=0.0)
        if s:
            scores[key] = s * 0.98
    # specificity: prefer the concept whose vocabulary covers MORE of the question's content words
    for key in list(scores):
        if key in ont.METRICS:
            d = ont.METRICS[key]
            vocab = set(toks(d["label"] + " " + " ".join(d["syn"])))
            scores[key] += 0.4 * len(qset & vocab) / max(1, len(qset))
    # qualifier exclusions: a more specific qualifier rules out the generic parent concept
    if "women" in qset:
        if "women_directors" in scores or re.search(r"\b(director|directors|board)\b", nq_pre := norm_text(q)):
            scores.pop("female_employees", None)
            scores.pop("total_employees", None)
        else:
            scores.pop("total_employees", None)
    if re.search(r"\bindependent\b", norm_text(q)):
        scores.pop("board_size", None)
    # a request for a quantity is answered from numeric data, not from policy text
    if _QTY_CUE.search(q) and any(k in ont.METRICS and v >= 0.9 for k, v in scores.items()):
        for k in [k for k in scores if k in ont.POLICY_TOPICS]:
            scores.pop(k)
    # disambiguate scope-2 variants and water variants by explicit qualifiers
    nq = norm_text(q)
    if "scope 2" in nq or "scope ii" in nq:
        for k in ("scope2_location", "scope2_market", "scope2_emissions"):
            scores.pop(k, None)
        pick = "scope2_market" if "market" in nq else ("scope2_location" if "location" in nq else "scope2_emissions")
        scores[pick] = 1.5
    # emission questions must resolve to an emission metric, never to the activity data behind it
    if re.search(r"\b(emission|emissions|ghg|co2|co2e|greenhouse)\b", nq):
        for k in [k for k in scores if k in ont.METRICS and ont.METRICS[k]["family"] != "emissions"]:
            scores.pop(k)
        if not any(k in scores for k in ("scope1_emissions", "scope2_location", "scope2_market", "scope2_emissions", "scope3_emissions")):
            if re.search(r"purchased electricity|grid electricity|electricity", nq):
                scores["scope2_market" if "market" in nq else ("scope2_location" if "location" in nq else "scope2_emissions")] = 1.2
            elif re.search(r"direct", nq):
                scores["scope1_emissions"] = 1.2
            elif re.search(r"value chain|upstream|downstream", nq):
                scores["scope3_emissions"] = 1.2
    if "scope2_emissions" in scores:
        if "market" in nq:
            scores = {"scope2_market": scores["scope2_emissions"] + 0.2}
        elif "location" in nq:
            scores = {"scope2_location": scores["scope2_emissions"] + 0.2}
    if re.search(r"\b(percentage|percent|%|share|proportion|ratio)\b", nq) and ("female_employees" in scores or "women" in nq):
        scores = {"female_employee_pct": 1.6}
    intensity = None
    if re.search(r"\b(intensity|per (rupee|inr|crore|tonne|ton|employee|unit)|emissions per)\b", nq):
        if re.search(r"(revenue|turnover|crore|rupee|inr)", nq):
            intensity = "intensity_revenue"
        elif re.search(r"(tonne|ton|production|output|manufactur|produced)", nq):
            intensity = "intensity_production"
        elif "employee" in nq:
            intensity = "intensity_employee"
        if intensity:
            scores = {intensity: 2.0}
    best, bs = (max(scores.items(), key=lambda x: x[1]) if scores else (None, 0.0))
    qtype = "yes_no" if _YES_START.match(q) else ("descriptive" if _DESC_START.match(q) else "numeric")
    if best in ont.POLICY_TOPICS and qtype == "numeric":
        qtype = "descriptive"
    if best and best not in ont.POLICY_TOPICS and not best.startswith("intensity") and qtype in ("yes_no", "descriptive"):
        qtype = "numeric"  # e.g. "How much ..." style phrased oddly; treat as numeric request
    period = strict_period(q)
    if not period:
        if re.search(r"previous year|prior year|last year", nq):
            period = "PREVIOUS"
        else:
            period = default_period
    facility = None
    for f in known_facilities or []:
        if f and re.search(r"\b" + re.escape(f) + r"\b", nq):
            facility = f
            break
    meta = ont.METRICS.get(best) or ont.POLICY_TOPICS.get(best) or {}
    return {"concept": best, "score": round(bs, 3), "pillar": meta.get("pillar"), "qtype": qtype, "period": period,
            "facility": facility, "label": meta.get("label"), "alternatives": sorted(scores.items(), key=lambda x: -x[1])[:3]}
