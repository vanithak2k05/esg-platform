"""Agent: Report Generation (HTML + PDF + JSON with full lineage)."""
from __future__ import annotations

import html
import json
from pathlib import Path

from .. import config, db
from ..registry import register
from .base import BaseAgent, Ctx

REPORT_DIR = config.DATA_DIR / "reports"
REPORT_DIR.mkdir(parents=True, exist_ok=True)


def collect(wid: str) -> dict:
    wf = db.one("SELECT * FROM workflows WHERE id=?", (wid,))
    answers = db.query("SELECT a.*, q.text, q.pillar, q.topic, q.sheet, q.cell, qn.filename qfile FROM answers a JOIN questions q ON q.id=a.question_id JOIN questionnaires qn ON qn.id=q.questionnaire_id WHERE a.workflow_id=? ORDER BY qn.filename, q.idx", (wid,))
    for a in answers:
        a["evidence"] = db.jload(a["evidence"], [])
        a["verification"] = db.jload(a["verification"], {})
    calcs = db.query("SELECT * FROM calculations WHERE workflow_id=?", (wid,))
    for c in calcs:
        c["steps"] = db.jload(c["steps"], [])
        c["factor_ref"] = db.jload(c["factor_ref"], [])
        c["meta"] = db.jload(c.pop("inputs"), {})
    conflicts = db.query("SELECT * FROM conflicts WHERE workflow_id=?", (wid,))
    for c in conflicts:
        c["values"] = db.jload(c["values_json"], [])
    comp = db.query("SELECT * FROM compliance_findings WHERE workflow_id=? ORDER BY framework, requirement_id", (wid,))
    for c in comp:
        c["detail"] = db.jload(c["detail"], {})
    runs = db.query("SELECT id,agent,task,status,attempt,duration_ms,error,started_at FROM agent_runs WHERE workflow_id=? ORDER BY seq, started_at", (wid,))
    from .. import store
    last_eval = store.latest_eval()
    return {"workflow": wf, "answers": answers, "calculations": calcs, "conflicts": conflicts, "compliance": comp, "runs": runs,
            "evaluation": last_eval}


def render_html(d: dict) -> str:
    e = html.escape
    wf = d["workflow"]
    rows = []
    for a in d["answers"]:
        ev = "<br>".join(f"<small>[{e(str(x.get('source_type')))}] {e(str(x.get('document')))} - {e(str(x.get('ref')))}: <i>{e(str(x.get('snippet'))[:160])}</i></small>" for x in a["evidence"])
        rows.append(f"<tr class='{a['status']}'><td>{e(a['text'])}</td><td>{e(a['answer'] or '')}</td><td>{a['status']}</td><td>{a['confidence'] if a['confidence'] is not None else ''}</td><td>{ev}</td></tr>")
    cal = "".join(f"<tr><td>{c['kind']}</td><td>{c['result']:,} {c['unit']}</td><td>{e(c['formula'])}</td><td>{e(', '.join(c['factor_ref']))}</td></tr>" for c in d["calculations"])
    con = "".join(f"<tr><td>{c['metric']} {c['facility'] or ''} {c['year'] or ''}</td><td>{e(c['kind'])}</td><td>{c['severity']}/{c['status']}</td><td>{e(c['evidence_request'])}</td></tr>" for c in d["conflicts"])
    cmp_ = "".join(f"<tr><td>{c['framework']}</td><td>{c['requirement_id']}</td><td>{e(c['title'])}</td><td><b>{c['status']}</b></td></tr>" for c in d["compliance"])
    ev = d["evaluation"]
    evh = ("<p>Not evaluated yet. Run <code>python eval/run_eval.py</code>.</p>" if not ev else
           f"<p>Measured on ground-truth set ({e(str(ev.get('dataset')))}) at {e(ev['at'])}: extraction F1 {ev['extraction']['f1']}, auto-fill accuracy {ev['autofill']['accuracy']} (hold-out {ev['autofill']['holdout_questionnaire_C']['accuracy']}), evidence coverage {ev['evidence']['coverage']}, validation pass rate {ev['validation']['pass_rate']}.</p>")
    return f"""<!doctype html><meta charset=utf-8><title>ESG Report {e(wf['id'])}</title>
<style>body{{font:14px system-ui;margin:2rem;color:#1b2a22}}table{{border-collapse:collapse;width:100%;margin:1rem 0}}td,th{{border:1px solid #cfd8d2;padding:6px;vertical-align:top}}th{{background:#e8f1ec}}
tr.insufficient{{background:#fdeeee}}tr.conflict,tr.needs_review{{background:#fff7dd}}tr.answered{{background:#f2faf5}}</style>
<h1>ESG Sustainability Report</h1><p><b>Objective:</b> {e(wf['objective'] or '')}<br><b>Workflow:</b> {wf['id']} &middot; {wf['status']} &middot; period {e(str(wf['period']))}</p>
<h2>Questionnaire answers (evidence-grounded)</h2><table><tr><th>Question</th><th>Answer</th><th>Status</th><th>Conf.</th><th>Evidence</th></tr>{''.join(rows)}</table>
<h2>Calculations (deterministic)</h2><table><tr><th>Kind</th><th>Result</th><th>Formula</th><th>Factors</th></tr>{cal}</table>
<h2>Conflicts requiring review</h2><table><tr><th>Metric</th><th>Kind</th><th>Severity/status</th><th>Evidence request</th></tr>{con or '<tr><td colspan=4>None</td></tr>'}</table>
<h2>Compliance mapping</h2><table><tr><th>Framework</th><th>Requirement</th><th>Title</th><th>Status</th></tr>{cmp_}</table>
<h2>Accuracy (measured)</h2>{evh}<h2>Agent trace</h2><table><tr><th>Agent</th><th>Task</th><th>Status</th><th>Attempt</th><th>ms</th></tr>{''.join(f"<tr><td>{r['agent']}</td><td>{r['task']}</td><td>{r['status']}</td><td>{r['attempt']}</td><td>{r['duration_ms']}</td></tr>" for r in d['runs'])}</table>"""


def render_pdf(d: dict, path: Path):
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from reportlab.lib import colors
    st = getSampleStyleSheet()
    small = st["BodyText"].clone("s")
    small.fontSize = 7
    small.leading = 9
    wf = d["workflow"]
    el = [Paragraph("ESG Sustainability Report", st["Title"]), Paragraph(f"Objective: {html.escape(wf['objective'] or '')}<br/>Workflow {wf['id']} - {wf['status']} - period {wf['period']}", st["Normal"]), Spacer(1, 8),
          Paragraph("Questionnaire answers", st["Heading2"])]
    data = [["Question", "Answer", "Status", "Conf.", "Evidence"]]
    for a in d["answers"]:
        ev = "; ".join(f"{x.get('document')} {x.get('ref')}" for x in a["evidence"][:2])
        data.append([Paragraph(html.escape(a["text"]), small), Paragraph(html.escape((a["answer"] or "")[:260]), small), a["status"], "" if a["confidence"] is None else a["confidence"], Paragraph(html.escape(ev), small)])
    t = Table(data, colWidths=[190, 220, 55, 35, 270], repeatRows=1)
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.3, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey), ("FONTSIZE", (0, 0), (-1, -1), 7), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    el += [t, Paragraph("Calculations", st["Heading2"])]
    for c in d["calculations"]:
        el.append(Paragraph(f"{c['kind']}: {c['result']:,} {c['unit']} - {html.escape(c['formula'])} (factors {', '.join(c['factor_ref'])})", small))
    el.append(Paragraph("Conflicts", st["Heading2"]))
    for c in d["conflicts"] or []:
        el.append(Paragraph(f"{c['metric']} {c['facility'] or ''} {c['year'] or ''} - {html.escape(c['kind'])} [{c['severity']}/{c['status']}]: {html.escape(c['evidence_request'])}", small))
    el.append(Paragraph("Compliance", st["Heading2"]))
    for c in d["compliance"]:
        el.append(Paragraph(f"{c['framework']} {c['requirement_id']}: {html.escape(c['title'])} - <b>{c['status']}</b>", small))
    SimpleDocTemplate(str(path), pagesize=landscape(A4), leftMargin=20, rightMargin=20).build(el)


@register
class ReportGenerationAgent(BaseAgent):
    name = "report_generation"
    description = "Assembles the final ESG report (HTML, PDF, JSON) with answers, evidence, calculations, conflicts, compliance, agent trace and the latest MEASURED evaluation scores."
    input_schema = {"workflow_id": "str"}
    output_schema = {"html": "path", "pdf": "path", "json": "path", "summary": "dict"}
    tools = ["reportlab", "HTML renderer"]

    def run(self, ctx: Ctx, params: dict) -> dict:
        d = collect(ctx.workflow_id)
        base = REPORT_DIR / ctx.workflow_id
        (base.with_suffix(".html")).write_text(render_html(d), encoding="utf-8")
        render_pdf(d, base.with_suffix(".pdf"))
        base.with_suffix(".json").write_text(json.dumps(d, indent=1, default=str), encoding="utf-8")
        summ = {"answers": len(d["answers"]), "answered": sum(a["status"] == "answered" for a in d["answers"]), "conflicts": len(d["conflicts"]),
                "insufficient": sum(a["status"] == "insufficient" for a in d["answers"]), "calculations": len(d["calculations"])}
        db.insert("reports", {"id": db.new_id("rep"), "workflow_id": ctx.workflow_id, "path": str(base), "created_at": db.now(), "summary": summ})
        return {"html": str(base.with_suffix(".html")), "pdf": str(base.with_suffix(".pdf")), "json": str(base.with_suffix(".json")), "summary": summ}
