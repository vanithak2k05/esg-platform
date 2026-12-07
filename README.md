# ESG Sustainability Intelligence Platform
Autonomous multi-agent AI for ESG reporting (BRSR, GRI, IFRS S1/S2, ESRS, GHG Protocol) - built for the Impactree Data Technologies internship assignment.

Upload PDFs (digital or scanned), Excel, Word and web pages -> metrics are extracted and normalised -> questionnaires of any layout are auto-filled with a source for every answer -> emissions are calculated deterministically -> conflicting values are surfaced (never silently picked) -> compliance is mapped per framework -> everything is traceable in an audit trail.

![architecture](docs/architecture.png)

## What it does (mapped to the brief)
| Brief requirement | Where |
|---|---|
| 12 agents: Orchestrator, Planner, Research, Web Search, Web Scraping, Document Extraction, ESG Mapping, RAG, Calculation, Compliance, Verification, Report Generation | `backend/app/agents/` (`control.py`, `ingest.py`, `knowledge.py`, `analysis.py`, `report.py`) |
| Dynamic agent registry (I/O schemas, tools, status, errors, logs) | `backend/app/registry.py`, `GET /api/agents`, UI "Agents & monitoring" |
| Semantic questionnaire mapping, any layout, 300-1,000+ questions, source per answer | `engines/mapping.py`, `engines/questionnaire.py`, `agents/knowledge.py` |
| Universal extraction: scanned/digital PDF, multi-sheet Excel (merged cells, hidden sheets, formulas), Word, OCR | `engines/extract.py` |
| Web research honouring robots.txt + rate limits, pagination, JS fallback, URL/date/timestamp tracking | `agents/ingest.py` |
| Hybrid retrieval (BM25 + semantic) with period/company/facility filters, primary vs secondary, duplicate detection | `engines/retrieval.py` |
| Deterministic Scope 1, 2 (location/market), 3 (partial), intensity KPIs, versioned referenced factors, no LLM maths | `engines/calc.py`, `backend/data/factors/emission_factors.json` |
| Compliance: missing disclosure vs non-compliance after applicability + materiality | `agents/analysis.py`, `backend/data/frameworks/frameworks.json` |
| Conflict detection (period/boundary/unit/actual-vs-estimated), evidence request, escalation | `engines/conflicts.py` |
| Observability: workflow dashboard, per-agent history, timeline, LLM/tool tracking (tokens, latency, cost, retries, errors) | `llm.py`, `agent_runs`/`llm_calls`/`tool_calls` tables, UI |
| Audit lineage + approval history, workflow resume after failure | `/api/answers/{id}/lineage`, `agents/control.py` (checkpoint/resume) |
| Accuracy: extraction, auto-fill, evidence coverage, validation pass rate on ground truth | `eval/run_eval.py` |

## Tech stack (and deviations from the suggested one)
- **Python 3.12 + FastAPI**, **React 18 + Vite + Tailwind + Recharts**, **SQLite**, `pdfplumber`, `pypdfium2` + **Tesseract** OCR, `python-docx`, `openpyxl`, `reportlab`.
- **Orchestration: custom checkpointed DAG engine instead of LangGraph.** The brief asks for resume-after-failure with per-attempt traces; storing a checkpoint after every task in SQLite gives exactly that with no framework coupling. Trade-off: no LangGraph ecosystem/tooling.
- **SQLite instead of Postgres/Mongo; in-process BM25 + TF-IDF instead of ChromaDB/FAISS.** Zero-setup, single-container deploy. Trade-off: single-writer DB and a lexical-semantic (ontology-expanded) retriever, **not neural embeddings**; this limits paraphrase recall (see hold-out score). Swapping `engines/retrieval.py` for embeddings is the intended upgrade path.
- **LLM is optional** (`ANTHROPIC_API_KEY`). Without it the pipeline is fully deterministic and no LLM calls/costs occur. With it, the LLM is used only for query expansion, objective parsing, fallback concept mapping and grounded summaries; all calls are tracked. Numbers are never computed by an LLM.

## Run locally
```bash
git clone <your-repo-url> && cd esg-platform
# backend
python -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements.txt
sudo apt-get install tesseract-ocr        # macOS: brew install tesseract
python eval/make_dataset.py               # regenerates sample_data/ (already committed)
# frontend
cd frontend && npm install && npm run build && cd ..
# run (serves API + dashboard on :8000)
uvicorn app.main:app --app-dir backend --port 8000
```
Open http://localhost:8000. For hot-reload frontend development: `cd frontend && npm run dev` (port 5173, proxies `/api`). API docs: http://localhost:8000/docs.

**Docker:** `docker compose up --build` (the Dockerfile has **not** been built in the authoring environment, which had no Docker daemon; build it once before relying on it).

### Environment variables
See `.env.example`: `ANTHROPIC_API_KEY` (optional), `ESG_API_KEY` (enables `X-API-Key` auth), `ESG_DATA_DIR`, `ESG_WEB_RATE_LIMIT`, `ESG_WEB_MAX_PAGES`, `ESG_AUTOFILL_MIN_SCORE`, `ESG_MAX_RETRIES`, `ESG_LLM_MODEL`.

## Try it in 2 minutes
1. **Documents** -> upload everything in `sample_data/Veridian*` (mark the press release *secondary*).
2. **Questionnaires** -> upload `Questionnaire_A_supplier.xlsx`.
3. **Workflows** -> select it -> *Run workflow*. Watch the plan, timeline and traces live.
4. Review answers, evidence lineage, conflicts, compliance; export the filled workbook and PDF report.
5. Recovery demo: run again with **Fault injection** (agent `calculation`, 3 failures) -> workflow fails -> **Resume** continues from the failed step.

## Tests
```bash
cd backend && python -m pytest tests -q      # 28 tests, ~5s; expected: 28 passed
python eval/run_eval.py                       # accuracy evaluation + 1,000-question stress test
```

## Dataset and measured accuracy
**Important:** the corpus is **synthetic** (fictional "Veridian Textiles Limited"; generated by `eval/make_dataset.py`) because no real public ESG report has been run through the pipeline yet (the build shell has no outbound network) - **replace or extend with real BRSR/GRI reports before submitting accuracy claims about real-world data**. It contains a digital PDF, a multi-sheet XLSX (merged cells, a formula cell with no cached value, a **hidden sheet** with a conflicting draft figure), a DOCX, a **scanned PDF** (OCR), and a secondary press release that duplicates one sentence and contradicts one figure. Ground truth: `eval/ground_truth/`. The extractor and mapper were developed against this set, so **dev scores overstate real-world performance**; the hold-out set is the more honest number. To measure on real BRSR/GRI reports, add files and labels in the same JSON format.

Last run: `2026-12-07T09:17:16+00:00` (numbers copied from `eval/results/latest.json`; the pre-fix run is kept in `eval/results/baseline_before_fixes.json`).

| Metric | Result |
|---|---|
| Extraction precision / recall / F1 (dev docs, 55 labelled metrics) | 1.0 / 1.0 / 1.0 |
| Auto-fill accuracy, all 225 questions | 0.9956 |
| - development questionnaires A+B (90 q) | 1.0 |
| - hold-out C (45 q) - **contaminated**: its failures were used to fix the mapper | 1.0 |
| - hold-out D (45 q) - **partly contaminated**: written before the fixes, same failure classes | 1.0 |
| - **hold-out E (45 q) - clean**: written after the fixes, evaluated once | **0.9778** |
| Evidence coverage (174/179 answered items have a verified citation) | 0.9721 |
| Evidence retrieval accuracy (cited the labelled source document) | 1.0 |
| Validation pass rate (215/225) | 0.9556 |
| OCR (scanned invoice): char similarity / word recall / Tesseract confidence | 1.0 / 1.0 / 0.9487 |
| Stress test: 1000 questions end-to-end | 10.81 s (92.5 q/s), accuracy 1.0 |

### Before / after the Priority-1 fixes
| Set | Before | After |
|---|---|---|
| A+B (dev) | 1.0 | 1.0 |
| C (hold-out, now contaminated) | 0.8222 | 1.0 |
| D (hold-out, written before fixes) | 0.8222 | 1.0 |
| E (clean, written after fixes) | n/a | 0.9778 (44/45) |

**The honest number is E: 0.9778.** C and D reached 1.0 partly because I fixed the failures they exposed, so they no longer measure generalisation. E's single miss: "Rate of accidents causing absence from work (per million hours)" -> `ltifr` returned *insufficient* (a safe miss; left unfixed on purpose rather than tuning on E). All sets were written by the same author as the mapper and the corpus is one synthetic company, so expect lower scores on real reports. The stress test reuses dev phrasings, so it measures speed/scale, not generalisation.

**The 10 failed validations (0.9556)** are all `needs_review` answers where the verifier is doing its job: 6 are Coimbatore water-withdrawal items with an open seeded conflict (`no_open_conflict`); 4 are corruption-case counts reported as "nil"/zero where the cited text has no raw digit (`snippet_contains_value`) - a verifier strictness issue, not a wrong value.

### How each metric is computed
- **Extraction P/R/F1**: predicted metric = TP if (document, metric, year, facility, normalised value within 0.5%) matches a labelled metric; P=TP/(TP+FP), R=TP/(TP+FN), F1=2PR/(P+R).
- **Auto-fill accuracy**: correct/total, where correct = right value (0.5% tol.) | "Yes" + evidence in right document | "insufficient" when truth has no evidence | "conflict" for seeded conflicts.
- **Evidence coverage**: answered items with >=1 citation to a registered document whose snippet contains the value.
- **Evidence retrieval accuracy**: among correct answers, share citing the labelled source file.
- **Validation pass rate**: answers passing every Verification-agent check (evidence exists, snippet contains value, calculation recomputed, unit/period match, no open conflict, confidence >= 0.5).
- **OCR accuracy**: `difflib` similarity between Tesseract output and the known rendered text.

## Honest limitations
- Synthetic dataset; scores on real, messy reports will be lower. Extraction is synonym/ontology + layout heuristics (29 metrics), not a learned model.
- Semantic matching is lexical-ontology based, not embeddings (see hold-out).
- Emission factors (`backend/data/factors/emission_factors.json`, version ref-2026.12): the **India grid factor 0.727 tCO2/MWh (FY2023-24) is verified against the official CEA CO2 Baseline Database v20.0**. The **DEFRA 2026 fuel/travel factors were read from third-party mirrors of the DEFRA tables, not the official spreadsheet, and are flagged `verified: false`**; no IPCC factors are used. Confirm against the primary DEFRA file before external reporting. A fiscal-year mismatch between factor and reporting period produces a visible warning.
- Scope 2: location-based and market-based are reported separately and labelled. India has no bundled residual-mix factor, so market-based uses the grid average for the uncovered remainder (stated in the result's `assumption`).
- Scope 3 is **partial**: only 3.6 (air passenger-km) and 3.7 (vehicle-km) are calculable; the other 13 categories are documented as unsupported - see `docs/SCOPE3.md`.
- Every calculated answer carries formula, factor id, value and source; Verification checks `calculation_has_formula_and_source`.
- Web Search relies on DuckDuckGo's HTML endpoint, which could not be reached from the authoring sandbox, so **Web Search was not verified live**. Web Scraping was verified against a local server (pagination, robots.txt block, secondary labelling, extraction); the JS-rendering fallback (Playwright) is untested.
- Fault injection is a chaos-test feature (clearly labelled in the UI), used to demonstrate recovery.
- No user accounts; a single shared `X-API-Key` protects the API.

## API (selected)
`POST /api/documents` · `POST /api/questionnaires` · `POST /api/workflows` · `POST /api/workflows/{id}/resume` · `GET /api/workflows/{id}` (plan, runs, LLM/tool calls, cost) · `GET /api/questionnaires/{id}/answers|export` · `POST /api/answers/{id}/approve|reject` · `GET /api/answers/{id}/lineage` · `GET /api/conflicts` · `POST /api/conflicts/{id}/resolve` · `GET /api/agents` · `GET /api/monitoring` · `GET /api/audit` · `GET /api/workflows/{id}/report.pdf|html|json` · `GET /api/eval/latest`. Full OpenAPI at `/docs`.

## Repository layout
```
backend/app/{agents,engines}  backend/data/{factors,frameworks}  backend/tests
frontend/src/pages              eval/{make_dataset.py,run_eval.py,ground_truth,results}
sample_data/                    docs/{architecture.*,DATABASE_SCHEMA.md,DEPLOYMENT.md,DEMO_SCRIPT.md}
```
