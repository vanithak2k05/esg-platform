"""Accuracy evaluation on the labelled ground-truth set. Every number printed/stored here is MEASURED.

    python eval/run_eval.py            # full evaluation + 1,000-question stress test
    python eval/run_eval.py --no-stress

Metric definitions (also in README):
  Extraction P/R/F1  : a predicted metric is a TP if (document, metric, year, facility, normalised value within 0.5%) matches a labelled one.
                       P = TP/(TP+FP), R = TP/(TP+FN), F1 = 2PR/(P+R).
  Auto-fill accuracy : correct answers / questions. Correct = right value (within 0.5%) | 'Yes' with evidence in the right document |
                       'insufficient' when the truth has no evidence | 'conflict' when the truth contains a seeded conflict.
  Evidence coverage  : answered (non-insufficient, non-conflict) answers that carry >=1 citation resolving to a registered document/calculation
                       AND whose cited snippet contains the stated value (qualitative: a policy keyword).
  Evidence retrieval : among correct answered questions, share whose citations include the labelled source document.
  Validation pass    : answers passing every Verification-agent check / all answers.
  OCR accuracy       : 1 - normalised Levenshtein-ratio error between OCR text and the known source text (difflib ratio).
"""
import argparse
import difflib
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["ESG_DATA_DIR"] = tempfile.mkdtemp(prefix="esg_eval_")
os.environ.pop("ANTHROPIC_API_KEY", None)  # evaluate the deterministic pipeline
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from app.engines.extract import fac_key  # noqa: E402
from app.main import app  # noqa: E402

GT = ROOT / "eval" / "ground_truth"
SAMPLES = ROOT / "sample_data"
client = TestClient(app)


def wait(wid, timeout=600):
    t0 = time.time()
    while time.time() - t0 < timeout:
        w = client.get(f"/api/workflows/{wid}").json()
        if w["status"] in ("completed", "failed"):
            return w
        time.sleep(0.5)
    raise TimeoutError


def close(a, b, tol=0.005):
    return abs(a - b) <= tol * max(abs(b), 1e-9) if b else abs(a) < 1e-6


def prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "precision": round(p, 4), "recall": round(r, 4), "f1": round(2 * p * r / (p + r), 4) if p + r else 0.0}


def evaluate_extraction():
    truth = json.load(open(GT / "metrics_truth.json"))
    got_all = client.get("/api/metrics").json()
    per_doc, TP, FP, FN = {}, 0, 0, 0
    for doc, exp in truth.items():
        got = [m for m in got_all if m["filename"] == doc]
        used, tp = set(), 0
        for e in exp:
            hit = next((i for i, m in enumerate(got) if i not in used and m["metric"] == e["metric"] and m["year"] == e["year"] and fac_key(m["facility"]) == e["facility"] and close(m["norm_value"], e["norm_value"])), None)
            if hit is not None:
                used.add(hit)
                tp += 1
        fp, fn = len(got) - tp, len(exp) - tp
        per_doc[doc] = prf(tp, fp, fn)
        TP, FP, FN = TP + tp, FP + fp, FN + fn
    return {**prf(TP, FP, FN), "per_document": per_doc, "labelled_metrics": sum(len(v) for v in truth.values())}


def judge(exp, a):
    """return (correct, evidence_doc_ok, evidence_covered)"""
    kind = exp[0]
    status = a["status"]
    ev = a["evidence"] or []
    docs = {e["document"] for e in ev}
    if kind == "insufficient":
        return status == "insufficient" and not ev and a["value"] is None, None, None
    if kind == "conflict":
        return status == "conflict", None, None
    answered = status in ("answered", "needs_review")
    covered = bool(ev) and a["verification"] is not None and any(c["check"] == "evidence_documents_exist" and c["passed"] for c in a["verification"]["checks"]) \
        and all(c["passed"] for c in a["verification"]["checks"] if c["check"] in ("snippet_contains_value", "value_matches_source_metric")) if answered else False
    if kind == "value":
        _, metric, norm, year, fac, doc = exp
        ok = answered and a["value"] is not None and close(a["value"], norm)
        doc_ok = (doc == "calc") or (doc in docs)
        return ok, doc_ok if ok else None, covered if answered else None
    if kind == "yes":
        _, topic, doc = exp
        ok = answered and (a["answer"] or "").startswith("Yes") if a["qtype"] == "yes_no" else answered
        return ok, (doc in docs) if ok else None, covered if answered else None
    return False, None, None


def category(exp, qid):
    if exp[0] == "value":
        return "calculated" if exp[5] == "calc" else "numeric"
    return {"yes": "policy_yes_no", "insufficient": "missing_evidence", "conflict": "seeded_conflict"}[exp[0]]


def score_questionnaire(qid, truth_list):
    ans = client.get(f"/api/questionnaires/{qid}/answers").json()["answers"]
    assert len(ans) == len(truth_list), (len(ans), len(truth_list))
    res = {"n": len(ans), "correct": 0, "by_category": {}, "answered": 0, "covered": 0, "ev_total": 0, "ev_doc_ok": 0, "ev_checked": 0, "verif_pass": 0, "wrong": []}
    for a, t in zip(ans, truth_list):
        exp = t["expect"]
        ok, doc_ok, covered = judge(exp, a)
        cat = category(exp, t["qid"])
        b = res["by_category"].setdefault(cat, {"n": 0, "correct": 0})
        b["n"] += 1
        b["correct"] += bool(ok)
        res["correct"] += bool(ok)
        if not ok:
            res["wrong"].append({"qid": t["qid"], "question": a["text"], "expected": exp, "status": a["status"], "answer": (a["answer"] or "")[:120]})
        if a["status"] in ("answered", "needs_review") and exp[0] in ("value", "yes"):
            res["answered"] += 1
            res["covered"] += bool(covered)
        if ok and doc_ok is not None:
            res["ev_checked"] += 1
            res["ev_doc_ok"] += bool(doc_ok)
        if a["verification"]:
            res["verif_pass"] += bool(a["verification"]["passed"])
    return res


def agg(parts):
    n = sum(p["n"] for p in parts)
    cat = {}
    for p in parts:
        for k, v in p["by_category"].items():
            c = cat.setdefault(k, {"n": 0, "correct": 0})
            c["n"] += v["n"]
            c["correct"] += v["correct"]
    return {"questions": n, "accuracy": round(sum(p["correct"] for p in parts) / n, 4), "correct": sum(p["correct"] for p in parts),
            "by_category": {k: {**v, "accuracy": round(v["correct"] / v["n"], 4)} for k, v in cat.items()}, "wrong": [w for p in parts for w in p["wrong"]],
            "_cov": (sum(p["covered"] for p in parts), sum(p["answered"] for p in parts)), "_ev": (sum(p["ev_doc_ok"] for p in parts), sum(p["ev_checked"] for p in parts)),
            "_ver": (sum(p["verif_pass"] for p in parts), n)}


def ocr_accuracy():
    import pypdfium2 as pdfium
    sys.path.insert(0, str(ROOT / "backend"))
    from app.engines.extract import _ocr_image
    truth = json.load(open(GT / "ocr_text.json"))
    out = {}
    for fn, text in truth.items():
        img = pdfium.PdfDocument(str(SAMPLES / fn))[0].render(scale=3).to_pil()
        got, conf = _ocr_image(img)
        norm = lambda s: " ".join(s.lower().split())  # noqa: E731
        char = difflib.SequenceMatcher(None, norm(text), norm(got)).ratio()
        tw, gw = norm(text).split(), norm(got).split()
        wacc = len(set(tw) & set(gw)) / len(set(tw))
        out[fn] = {"char_similarity": round(char, 4), "word_recall": round(wacc, 4), "tesseract_mean_confidence": round(conf, 4)}
    return out


def main(stress=True):
    t_start = time.time()
    for f in sorted(SAMPLES.glob("Veridian*")):
        client.post("/api/documents", files={"files": (f.name, f.read_bytes())}, data={"source_type": "secondary" if "Press" in f.name else "primary"})
    qids = {}
    for name in ("Questionnaire_A_supplier.xlsx", "Questionnaire_B_investor.csv", "Questionnaire_C_holdout.csv", "Questionnaire_D_holdout2.csv", "Questionnaire_E_holdout3.csv"):
        qids[name] = client.post("/api/questionnaires", files={"file": (name, (SAMPLES / name).read_bytes())}).json()["id"]
    wid = client.post("/api/workflows", json={"objective": "Evaluation run: fill questionnaires and assess ESG compliance for FY2023-24", "questionnaire_ids": list(qids.values()), "period": "FY2023-24"}).json()["id"]
    wf = wait(wid)
    assert wf["status"] == "completed", wf["error"]
    truth = json.load(open(GT / "questionnaire_truth.json"))
    sc = {name: score_questionnaire(q, truth) for name, q in qids.items()}
    dev = agg([sc["Questionnaire_A_supplier.xlsx"], sc["Questionnaire_B_investor.csv"]])
    hold = agg([sc["Questionnaire_C_holdout.csv"]])
    hold2 = agg([sc["Questionnaire_D_holdout2.csv"]])
    hold3 = agg([sc["Questionnaire_E_holdout3.csv"]])
    both = agg(list(sc.values()))
    ext = evaluate_extraction()
    result = {
        "dataset": "SYNTHETIC Veridian Textiles corpus (5 docs: digital PDF, multi-sheet XLSX w/ merged+hidden+formula, DOCX, scanned PDF, press release) - see README",
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "extraction": {k: v for k, v in ext.items()},
        "autofill": {"accuracy": both["accuracy"], "questions": both["questions"], "dev_questionnaires_A_B": {k: dev[k] for k in ("questions", "accuracy", "by_category")},
                     "holdout_questionnaire_C": {k: hold[k] for k in ("questions", "accuracy", "by_category")},
                     "holdout2_questionnaire_D": {k: hold2[k] for k in ("questions", "accuracy", "by_category")}, "errors_D": hold2["wrong"], "holdout3_questionnaire_E": {k: hold3[k] for k in ("questions", "accuracy", "by_category")}, "errors_E": hold3["wrong"], "errors_C": hold["wrong"], "errors": both["wrong"]},
        "evidence": {"coverage": round(both["_cov"][0] / both["_cov"][1], 4) if both["_cov"][1] else None, "answered_with_evidence": both["_cov"], "retrieval_accuracy": round(both["_ev"][0] / both["_ev"][1], 4) if both["_ev"][1] else None, "retrieval_checked": both["_ev"]},
        "validation": {"pass_rate": round(both["_ver"][0] / both["_ver"][1], 4), "passed": both["_ver"][0], "total": both["_ver"][1]},
        "ocr": ocr_accuracy(),
        "pipeline_seconds": round(time.time() - t_start, 1),
    }
    if stress:
        q = client.post("/api/questionnaires", files={"file": ("Questionnaire_STRESS_1000.xlsx", (SAMPLES / "Questionnaire_STRESS_1000.xlsx").read_bytes())}).json()
        t0 = time.time()
        w2 = client.post("/api/workflows", json={"objective": "Stress test: 1000-question questionnaire FY2023-24", "questionnaire_ids": [q["id"]], "period": "FY2023-24"}).json()["id"]
        wf2 = wait(w2)
        dt = time.time() - t0
        by_id = {t["qid"]: t["expect"] for t in truth}
        ids = json.load(open(GT / "stress_qids.json"))
        ans = client.get(f"/api/questionnaires/{q['id']}/answers").json()["answers"]
        ok = sum(judge(by_id[i], a)[0] for i, a in zip(ids, ans))
        runs = {r["agent"]: r["duration_ms"] for r in wf2["runs"] if r["status"] == "success"}
        result["stress_test"] = {"questions": q["n_questions"], "status": wf2["status"], "total_seconds": round(dt, 2), "esg_mapping_seconds": round(runs.get("esg_mapping", 0) / 1000, 2),
                                 "questions_per_second": round(q["n_questions"] / max(dt, 1e-6), 1), "autofill_accuracy": round(ok / len(ans), 4), "correct": ok}
    out = ROOT / "eval" / "results"
    out.mkdir(exist_ok=True)
    (out / "latest.json").write_text(json.dumps(result, indent=1))
    print(json.dumps({k: v for k, v in result.items() if k not in ("extraction",)} | {"extraction": {k: v for k, v in result["extraction"].items() if k != "per_document"}}, indent=1)[:6000])
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-stress", action="store_true")
    main(not ap.parse_args().no_stress)
