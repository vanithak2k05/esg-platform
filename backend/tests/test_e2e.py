from conftest import SAMPLES, wait_wf


def test_health(client):
    h = client.get("/api/health").json()
    assert h["status"] == "ok" and h["agents"] == 12


def test_twelve_agents_registered(client):
    names = {a["name"] for a in client.get("/api/agents").json()}
    assert names == {"orchestrator", "planner", "research", "web_search", "web_scraping", "document_extraction", "esg_mapping", "rag", "calculation", "compliance", "verification", "report_generation"}


def test_workflow_completes_and_traces(loaded):
    wf = loaded["wf"]
    assert wf["status"] == "completed", wf.get("error")
    agents_run = {r["agent"] for r in wf["runs"] if r["status"] == "success"}
    assert {"planner", "document_extraction", "research", "rag", "calculation", "esg_mapping", "compliance", "verification", "report_generation"} <= agents_run


def test_all_formats_extracted(client, loaded):
    docs = {d["filename"]: d for d in client.get("/api/documents").json()}
    assert len(docs) == 5 and all(d["status"] == "processed" for d in docs.values())
    scanned = next(d for n, d in docs.items() if "SCANNED" in n)
    assert scanned["meta"]["ocr_used"] is True and scanned["n_metrics"] >= 2


def test_calculations_deterministic(client, loaded):
    res = client.get(f"/api/workflows/{loaded['wid']}/results").json()
    c = {x["kind"]: x["result"] for x in res["calculations"]}
    assert abs(c["scope1"] - 656.5696) < 0.01
    assert abs(c["scope2_location"] - 7997.0) < 0.01
    assert abs(c["scope2_market"] - 6543.0) < 0.01


def test_conflicts_detected_never_silently_picked(client, loaded):
    res = client.get(f"/api/workflows/{loaded['wid']}/results").json()
    keys = {(c["metric"], c["facility"]) for c in res["conflicts"]}
    assert ("water_withdrawal", "pune") in keys and ("female_employee_pct", None) in keys
    for a in res["answers"]:
        if a["topic"] in ("water_withdrawal", "female_employee_pct") and ("Pune" in a["text"] or "women" in a["text"].lower() or "female" in a["text"].lower()):
            assert a["status"] in ("conflict", "answered")
    pune = [a for a in res["answers"] if "Pune" in a["text"] and "ater" in a["text"]]
    assert pune and all(a["status"] == "conflict" for a in pune)


def test_insufficient_not_fabricated(client, loaded):
    res = client.get(f"/api/workflows/{loaded['wid']}/results").json()
    s3 = [a for a in res["answers"] if "Scope 3" in a["text"]]
    assert s3 and all(a["status"] == "insufficient" and not a["evidence"] and a["value"] is None for a in s3)


def test_evidence_citations_and_values(client, loaded):
    res = client.get(f"/api/workflows/{loaded['wid']}/results").json()
    emp = next(a for a in res["answers"] if "total number of employees" in a["text"])
    assert emp["value"] == 2450 and emp["evidence"][0]["ref"] and emp["evidence"][0]["document"]


def test_compliance_distinguishes_missing_from_noncompliance(client, loaded):
    res = client.get(f"/api/workflows/{loaded['wid']}/results").json()
    st = {c["requirement_id"]: c["status"] for c in res["compliance"]}
    assert st["ESRS-E1-5"] == "not_applicable" and st["S2-29a"] == "not_applicable"
    assert st["GRI-305-3"] == "missing_disclosure"
    assert st["BRSR-BOARD"] == "compliant"


def test_report_files(client, loaded):
    for fmt in ("html", "pdf", "json"):
        r = client.get(f"/api/workflows/{loaded['wid']}/report.{fmt}")
        assert r.status_code == 200 and len(r.content) > 500


def test_approval_and_lineage(client, loaded):
    res = client.get(f"/api/questionnaires/{loaded['qid']}/answers").json()["answers"]
    a = next(x for x in res if x["status"] == "answered")
    assert client.post(f"/api/answers/{a['answer_id']}/approve", json={"actor": "qa", "comment": "ok"}).status_code == 200
    assert client.post(f"/api/answers/{a['answer_id']}/reject", json={"actor": "qa"}).status_code == 422  # comment required
    lin = client.get(f"/api/answers/{a['answer_id']}/lineage").json()
    assert lin["agent_task"]["agent"] == "esg_mapping" and lin["approvals"] and lin["documents"]


def test_resolve_conflict_requires_justification(client, loaded):
    c = next(x for x in client.get(f"/api/conflicts?workflow_id={loaded['wid']}").json() if x["metric"] == "water_withdrawal")
    r = client.post(f"/api/conflicts/{c['id']}/resolve", json={"metric_id": c["values"][0]["metric_id"], "comment": " "})
    assert r.status_code == 422


def test_export_filled_questionnaire(client, loaded):
    r = client.get(f"/api/questionnaires/{loaded['qid']}/export")
    assert r.status_code == 200 and r.content[:2] == b"PK"


def test_failure_injection_and_resume(client):
    ids = [d["id"] for d in client.get("/api/documents").json()]
    wid = client.post("/api/workflows", json={"objective": "Recovery test FY2023-24", "document_ids": ids, "inject_failure": {"agent": "calculation", "times": 3}}).json()["id"]
    wf = wait_wf(client, wid)
    assert wf["status"] == "failed" and "calculation" in wf["error"]
    failed = [r for r in wf["runs"] if r["status"] == "failed"]
    assert len(failed) == 3
    assert "extract" in wf["completed_tasks"] and "calculate" not in wf["completed_tasks"]
    assert client.post(f"/api/workflows/{wid}/resume").status_code == 200
    wf2 = wait_wf(client, wid)
    assert wf2["status"] == "completed"
    ext_runs = [r for r in wf2["runs"] if r["agent"] == "document_extraction" and r["status"] == "success"]
    assert len(ext_runs) == 1  # not re-run on resume


def test_auth_when_configured(monkeypatch, client):
    from app import config
    monkeypatch.setattr(config, "API_KEY", "secret")
    assert client.get("/api/agents").status_code == 401
    assert client.get("/api/agents", headers={"X-API-Key": "secret"}).status_code == 200
    assert client.get("/api/health").status_code == 200
