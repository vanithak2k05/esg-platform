import json

from conftest import wait_wf
from app.engines import calc, conflicts as cf, ontology as ont, extract as ex, retrieval as rt
from app.engines.mapping import classify_question


def test_unit_normalisation():
    assert ont.normalise(5, "MWh", "energy") == (18.0, "GJ")
    assert ont.normalise(62000, "kg", "mass") == (62.0, "tonnes")
    assert ont.normalise(4800000, "kWh", "electricity")[0] == 4800000
    assert ont.normalise(1, "furlong", "energy") is None


def test_year_normalisation_and_facility_key():
    assert ex.norm_year("FY2023-24") == "FY2023-24" and ex.norm_year("FY 2024") == "FY2024"
    assert ex.fac_key("Pune Plant") == ex.fac_key("pune facility") == "pune" and ex.fac_key("All plants") is None


def test_sentence_extraction_years_not_read_as_values():
    m = ex.scan_line("Scope 1 emissions in FY2023-24 were 1,234.5 tCO2e at the Pune Plant.", "p1", {"year": None, "facility": None, "boundary": None})
    assert (m[0]["value"], m[0]["year"], m[0]["facility"]) == (1234.5, "FY2023-24", "Pune Plant")


def test_scope2_market_vs_location_not_confused():
    assert ex.match_metric("Scope 2 emissions (market-based)") == "scope2_market"
    assert ex.match_metric("Scope 2 emissions location based") == "scope2_location"


def _row(i, metric, val, unit="kL", basis="actual", fac="Pune Plant", src="primary", doc="a.xlsx", boundary=None):
    n = ont.normalise(val, unit, ont.METRICS[metric]["family"])
    return {"id": i, "metric": metric, "year": "FY2023-24", "facility": fac, "norm_value": n[0], "norm_unit": n[1], "value": val, "unit": unit, "basis": basis,
            "boundary": boundary, "ref": "A1", "filename": doc, "source_type": src, "confidence": 0.9, "document_id": doc}


def test_conflict_kinds():
    c = cf.detect([_row("1", "water_withdrawal", 100), _row("2", "water_withdrawal", 130, basis="estimated")])
    assert c and c[0]["kind"].startswith("basis_mismatch") and c[0]["severity"] == "high"
    c = cf.detect([_row("1", "water_withdrawal", 100), _row("2", "water_withdrawal", 100.2)])  # within 0.5% => same
    assert c == []
    c = cf.detect([_row("1", "total_energy_consumption", 5200, "kWh"), _row("2", "total_energy_consumption", 5200, "MWh")])
    assert c and c[0]["kind"] == "unit_mismatch_suspected"
    c = cf.detect([_row("1", "water_withdrawal", 60, fac="A Plant"), _row("2", "water_withdrawal", 40, fac="B Plant"), _row("3", "water_withdrawal", 130, fac=None)])
    assert any(x["kind"].startswith("aggregation") for x in c)


def test_calc_blocks_conflicted_inputs():
    rows = [_row("1", "diesel_consumption", 1000, "litres"), _row("2", "diesel_consumption", 2000, "litres", basis="estimated")]
    conf = cf.detect(rows)
    chosen, skipped = calc.pick_inputs(rows, "FY2023-24", cf.blocked_keys(conf))
    assert chosen == {} and skipped and calc.scope1(chosen, calc.load_factors()) is None


def test_calc_scope1_formula():
    rows = [_row("1", "diesel_consumption", 1000, "litres")]
    chosen, _ = calc.pick_inputs(rows, "FY2023-24", set())
    r = calc.scope1(chosen, calc.load_factors())
    assert abs(r["result"] - 2.66155) < 1e-3 and r["factor_ref"] == ["EF-DIESEL-L-DEFRA2026"]


def test_semantic_mapping_paraphrases():
    assert classify_question("How many people are on the company payroll?")["concept"] == "total_employees"
    assert classify_question("Report Scope 2 emissions (market-based)")["concept"] == "scope2_market"
    assert classify_question("Quantity of plastic waste in tonnes")["concept"] is None  # no hallucinated mapping
    assert classify_question("Energy consumed in the previous year")["period"] == "PREVIOUS"


def test_duplicate_evidence_detection():
    a = {"id": "1", "text": "Lost time injury frequency rate (LTIFR) was 0.42 per million hours worked.", "source_type": "primary", "document_id": "d1"}
    b = {"id": "2", "text": "Lost time injury frequency rate (LTIFR) was 0.42 per million hours worked.", "source_type": "secondary", "document_id": "d2"}
    rt.mark_duplicates([a, b])
    assert b["dup_of"] == "1" and a["dup_of"] is None
    assert rt.independent_sources([{**a}, {**b}]) == 1


def test_real_noncompliance_vs_missing_disclosure(client):
    txt = ("Company: Acme Industries Limited\nFY2023-24 governance disclosure.\nThe Board of Directors comprises 9 directors, including 2 independent directors and 0 women directors.\n")
    up = client.post("/api/documents", files={"files": ("acme_board.txt", txt.encode())}, data={"source_type": "primary"}).json()
    wid = client.post("/api/workflows", json={"objective": "Compliance check BRSR FY2023-24", "document_ids": [up[0]["id"]], "frameworks": ["BRSR"], "period": "FY2023-24"}).json()["id"]
    assert wait_wf(client, wid)["status"] == "completed"
    st = {c["requirement_id"]: c for c in client.get(f"/api/workflows/{wid}/results").json()["compliance"]}
    assert st["BRSR-BOARD"]["status"] == "non_compliance" and st["BRSR-BOARD"]["detail"]["violations"]
    assert st["BRSR-A-WOMEN"]["status"] in ("non_compliance", "partial")
    assert st["BRSR-P6-E1"]["status"] == "missing_disclosure"   # no evidence at all => missing, NOT non-compliant


def test_not_applicable_by_jurisdiction(client):
    ids = [d["id"] for d in client.get("/api/documents").json()][:1]
    wid = client.post("/api/workflows", json={"objective": "BRSR check FY2023-24", "document_ids": ids, "frameworks": ["BRSR"], "jurisdiction": "US", "listed": False}).json()["id"]
    wait_wf(client, wid)
    st = {c["status"] for c in client.get(f"/api/workflows/{wid}/results").json()["compliance"]}
    assert st == {"not_applicable"}


def test_robots_blocked_url_is_skipped(client, monkeypatch):
    from app.agents import ingest
    monkeypatch.setattr(ingest, "robots_allowed", lambda url, c: False)
    ids = [d["id"] for d in client.get("/api/documents").json()][:1]
    wid = client.post("/api/workflows", json={"objective": "scrape FY2023-24", "document_ids": ids, "urls": ["https://example.org/esg"]}).json()["id"]
    wf = wait_wf(client, wid)
    scrape = next(r for r in wf["runs"] if r["agent"] == "web_scraping")
    assert scrape["output"]["skipped"][0]["reason"] == "disallowed by robots.txt" and scrape["output"]["fetched"] == []


def test_scraper_pagination_robots_and_secondary_evidence(client, monkeypatch):
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from app import config
    pages = {"/esg": '<html><body><h1>Sustainability FY2023-24</h1><p>Total energy consumption was 1,000 GJ.</p><a rel="next" href="/esg2">next</a></body></html>',
             "/esg2": "<html><body><p>Water consumption was 500 kL in FY2023-24.</p></body></html>",
             "/robots.txt": "User-agent: *\nDisallow: /private\n", "/private": "<html><body>Total waste generated 9 tonnes</body></html>"}

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            body = pages.get(self.path)
            self.send_response(200 if body else 404)
            self.send_header("Content-Type", "text/plain" if self.path == "/robots.txt" else "text/html")
            self.end_headers()
            self.wfile.write((body or "").encode())

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    monkeypatch.setattr(config, "WEB_RATE_LIMIT_SECONDS", 0.2)
    ids = [d["id"] for d in client.get("/api/documents").json()][:1]
    wid = client.post("/api/workflows", json={"objective": "scrape FY2023-24", "document_ids": ids, "urls": [base + "/esg", base + "/private"]}).json()["id"]
    wf = wait_wf(client, wid)
    out = next(r for r in wf["runs"] if r["agent"] == "web_scraping")["output"]
    assert out["fetched"][0]["pages_followed"] == 2 and out["fetched"][0]["retrieved_at"]
    assert out["skipped"][0]["reason"] == "disallowed by robots.txt"
    web = [d for d in client.get("/api/documents").json() if d["url"] and d["url"].endswith("/esg")][0]
    assert web["source_type"] == "secondary" and web["status"] == "processed"
    mets = {(m["metric"], m["norm_value"]) for m in client.get(f"/api/metrics?document_id={web['id']}").json()}
    assert ("total_energy_consumption", 1000.0) in mets and ("water_consumption", 500.0) in mets
