# Database schema (SQLite)

Source of truth: `backend/app/schema.sql`.

```sql
-- ESG Intelligence Platform: SQLite schema (also rendered in docs/DATABASE_SCHEMA.md)
CREATE TABLE IF NOT EXISTS documents (
  id TEXT PRIMARY KEY, filename TEXT, path TEXT, kind TEXT, company TEXT,
  period TEXT, source_type TEXT DEFAULT 'primary',   -- primary | secondary
  url TEXT, retrieved_at TEXT, content_hash TEXT, status TEXT, pages INTEGER,
  uploaded_at TEXT, meta TEXT);
CREATE TABLE IF NOT EXISTS chunks (
  id TEXT PRIMARY KEY, document_id TEXT, ref TEXT, text TEXT, facility TEXT,
  period TEXT, company TEXT, source_type TEXT, dup_of TEXT, text_hash TEXT);
CREATE TABLE IF NOT EXISTS metrics (
  id TEXT PRIMARY KEY, document_id TEXT, chunk_id TEXT, metric TEXT, pillar TEXT,
  value REAL, unit TEXT, norm_value REAL, norm_unit TEXT, year TEXT, facility TEXT,
  ref TEXT, confidence REAL, basis TEXT DEFAULT 'actual', boundary TEXT,
  snippet TEXT, workflow_id TEXT);
CREATE TABLE IF NOT EXISTS workflows (
  id TEXT PRIMARY KEY, objective TEXT, status TEXT, company TEXT, period TEXT,
  plan TEXT, state TEXT, created_at TEXT, updated_at TEXT, finished_at TEXT,
  error TEXT, params TEXT);
CREATE TABLE IF NOT EXISTS agent_runs (
  id TEXT PRIMARY KEY, workflow_id TEXT, agent TEXT, task TEXT, status TEXT,
  attempt INTEGER, input TEXT, output TEXT, error TEXT, started_at TEXT,
  finished_at TEXT, duration_ms REAL, seq INTEGER);
CREATE TABLE IF NOT EXISTS llm_calls (
  id TEXT PRIMARY KEY, workflow_id TEXT, agent TEXT, model TEXT, purpose TEXT,
  tokens_in INTEGER, tokens_out INTEGER, latency_ms REAL, cost_usd REAL,
  status TEXT, error TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS tool_calls (
  id TEXT PRIMARY KEY, workflow_id TEXT, agent TEXT, tool TEXT, target TEXT,
  status TEXT, latency_ms REAL, detail TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS questionnaires (
  id TEXT PRIMARY KEY, filename TEXT, uploaded_at TEXT, n_questions INTEGER);
CREATE TABLE IF NOT EXISTS questions (
  id TEXT PRIMARY KEY, questionnaire_id TEXT, idx INTEGER, text TEXT,
  sheet TEXT, cell TEXT, topic TEXT, pillar TEXT, expected_unit TEXT, qtype TEXT);
CREATE TABLE IF NOT EXISTS answers (
  id TEXT PRIMARY KEY, question_id TEXT, workflow_id TEXT, status TEXT,
  answer TEXT, value REAL, unit TEXT, confidence REAL, evidence TEXT,
  calc_id TEXT, agent_run_id TEXT, verification TEXT, approval_status TEXT DEFAULT 'pending',
  reason TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS calculations (
  id TEXT PRIMARY KEY, workflow_id TEXT, kind TEXT, result REAL, unit TEXT,
  inputs TEXT, factor_ref TEXT, formula TEXT, steps TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS conflicts (
  id TEXT PRIMARY KEY, workflow_id TEXT, metric TEXT, facility TEXT, year TEXT,
  kind TEXT, values_json TEXT, severity TEXT, status TEXT DEFAULT 'open',
  resolution TEXT, evidence_request TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS compliance_findings (
  id TEXT PRIMARY KEY, workflow_id TEXT, framework TEXT, requirement_id TEXT,
  title TEXT, applicable INTEGER, material INTEGER, status TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS approvals (
  id TEXT PRIMARY KEY, target_type TEXT, target_id TEXT, action TEXT,
  actor TEXT, comment TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS audit_events (
  id TEXT PRIMARY KEY, workflow_id TEXT, entity_type TEXT, entity_id TEXT,
  event TEXT, actor TEXT, detail TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS reports (
  id TEXT PRIMARY KEY, workflow_id TEXT, path TEXT, created_at TEXT, summary TEXT);
CREATE TABLE IF NOT EXISTS eval_runs (
  id TEXT PRIMARY KEY, at TEXT, result TEXT);
CREATE INDEX IF NOT EXISTS ix_chunks_doc ON chunks(document_id);
CREATE INDEX IF NOT EXISTS ix_metrics_doc ON metrics(document_id);
CREATE INDEX IF NOT EXISTS ix_runs_wf ON agent_runs(workflow_id);
CREATE INDEX IF NOT EXISTS ix_answers_q ON answers(question_id);
```
