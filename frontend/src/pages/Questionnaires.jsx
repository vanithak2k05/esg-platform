import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { download, get, post, upload } from '../api'
import { Badge, Conf, Err, Page, Table, usePoll } from '../ui'

function Lineage({ id, onClose, onChange }) {
  const [l, err, reload] = usePoll(() => get(`/answers/${id}/lineage`), 0, [id])
  const [comment, setComment] = useState(''); const [e2, setE2] = useState(null)
  const act = async (a) => { setE2(null); try { await post(`/answers/${id}/${a}`, { actor: 'reviewer', comment }); setComment(''); reload(); onChange() } catch (e) { setE2(e) } }
  return (
    <div className="fixed inset-0 bg-black/30 z-20 flex justify-end" onClick={onClose}><div className="bg-white w-full max-w-xl h-full overflow-auto p-5 space-y-4" onClick={(e) => e.stopPropagation()}>
      <div className="flex justify-between"><h3 className="font-display text-xl font-bold">Answer lineage</h3><button className="btn-ghost" onClick={onClose}>Close</button></div><Err e={err || e2} />
      {l && <>
        <div><div className="text-xs text-slate-500">Question ({l.question.questionnaire} · {l.question.cell})</div><div className="font-medium">{l.question.text}</div></div>
        <div className="card !p-3"><div className="text-xs text-slate-500">Answer</div><div>{l.answer.text}</div><div className="mt-1 flex gap-2"><Badge s={l.answer.status} /><Badge s={l.answer.approval_status} /><Conf v={l.answer.confidence} /></div></div>
        <div><h4 className="font-semibold text-sm">1 · Agent task</h4><p className="text-sm">{l.agent_task ? `${l.agent_task.agent} · task ${l.agent_task.task} · ${l.agent_task.status} · ${Math.round(l.agent_task.duration_ms)}ms` : '—'}</p></div>
        <div><h4 className="font-semibold text-sm">2 · Evidence</h4>{l.evidence.length === 0 && <p className="text-sm text-rose-700">No evidence — insufficient information.</p>}{l.evidence.map((e, i) => <div key={i} className="border-l-4 border-leaf-500 pl-3 my-2 text-sm"><div className="font-medium">{e.document} <span className="text-xs text-slate-500">[{e.ref}] · {e.source_type}{e.dup_of ? ' · DUPLICATE (not independent)' : ''}</span></div><div className="text-slate-700 italic">“{e.snippet}”</div></div>)}</div>
        <div><h4 className="font-semibold text-sm">3 · Source documents</h4>{l.documents.map((d) => <p key={d.id} className="text-sm">{d.filename} · {d.source_type}{d.url ? ` · ${d.url} retrieved ${d.retrieved_at}` : ''} <span className="text-xs text-slate-400">sha256 {d.content_hash?.slice(0, 10)}…</span></p>)}</div>
        {l.calculation && <div><h4 className="font-semibold text-sm">4 · Calculation</h4><p className="text-sm">{l.calculation.kind}: {l.calculation.result} {l.calculation.unit}<br />{l.calculation.formula}</p><pre className="text-xs bg-slate-50 p-2 rounded max-h-48 overflow-auto">{JSON.stringify(l.calculation.steps, null, 1)}</pre></div>}
        <div><h4 className="font-semibold text-sm">5 · Verification</h4>{l.verification?.checks.map((c) => <p key={c.check} className="text-sm">{c.passed ? '✅' : '❌'} {c.check} <span className="text-slate-500">{c.detail}</span></p>)}</div>
        <div><h4 className="font-semibold text-sm">6 · Approval history</h4>{l.approvals.length === 0 && <p className="text-sm text-slate-500">No decisions yet</p>}{l.approvals.map((a) => <p key={a.id} className="text-sm">{a.at.slice(0, 19)} · {a.actor} · <b>{a.action}</b> · {a.comment}</p>)}
          <textarea className="input mt-2" placeholder="Comment (required to reject)" value={comment} onChange={(e) => setComment(e.target.value)} /><div className="flex gap-2 mt-2"><button className="btn" onClick={() => act('approve')}>Approve</button><button className="btn-ghost" onClick={() => act('reject')}>Reject</button></div></div>
        <div><h4 className="font-semibold text-sm">Audit events</h4>{l.audit.map((a) => <p key={a.id} className="text-xs text-slate-600">{a.at.slice(0, 19)} · {a.actor} · {a.event}</p>)}</div></>}
    </div></div>)
}

export default function Questionnaires() {
  const [qs, e0, reloadQ] = usePoll(() => get('/questionnaires'), 4000)
  const [qid, setQid] = useState(''); const cur = qid || qs?.[0]?.id
  const [data, e1, reload] = usePoll(() => (cur ? get(`/questionnaires/${cur}/answers`) : Promise.resolve(null)), 3000, [cur])
  const [err, setErr] = useState(null); const [lin, setLin] = useState(null); const [filter, setFilter] = useState('all'); const f = useRef()
  const up = async () => { const file = f.current.files[0]; if (!file) return setErr(new Error('choose a questionnaire file (xlsx, csv, docx, pdf, txt)')); const fd = new FormData(); fd.append('file', file); setErr(null)
    try { const r = await upload('/questionnaires', fd); setQid(r.id); f.current.value = ''; reloadQ() } catch (e) { setErr(e) } }
  const rows = (data?.answers || []).filter((a) => filter === 'all' || (a.status || 'unprocessed') === filter)
  const counts = (data?.answers || []).reduce((c, a) => { const k = a.status || 'unprocessed'; c[k] = (c[k] || 0) + 1; return c }, {})
  return (
    <Page title="Questionnaires" sub="Upload any questionnaire layout — the question column is detected automatically, wording and column names are not assumed. Run a workflow to auto-fill; every answer links to its evidence." actions={cur && <button className="btn" onClick={() => download(`/questionnaires/${cur}/export`, 'filled_questionnaire')}>Export filled file</button>}>
      <div className="card flex flex-wrap gap-3 items-end"><div><label className="text-xs block">Upload questionnaire</label><input ref={f} type="file" className="input" accept=".xlsx,.xlsm,.csv,.docx,.pdf,.txt,.md" /></div><button className="btn" onClick={up}>Upload</button>
        <div className="ml-auto"><label className="text-xs block">Questionnaire</label><select className="input" value={cur || ''} onChange={(e) => setQid(e.target.value)}>{(qs || []).map((q) => <option key={q.id} value={q.id}>{q.filename} ({q.n_questions})</option>)}</select></div>
        <Link to="/app/workflows" className="btn-ghost">Run auto-fill workflow →</Link></div>
      <Err e={err || e0 || e1} />
      {data && <div className="flex flex-wrap gap-2 items-center">{['all', 'answered', 'conflict', 'insufficient', 'needs_review', 'unprocessed'].map((s) => <button key={s} className={filter === s ? 'btn' : 'btn-ghost'} onClick={() => setFilter(s)}>{s.replace('_', ' ')} {s === 'all' ? data.answers.length : counts[s] || 0}</button>)}{data.workflow_id && <span className="text-xs text-slate-500">from {data.workflow_id}</span>}</div>}
      <div className="card"><Table rows={rows} cols={[{ k: 'idx', h: '#', r: (r) => r.idx + 1 }, { k: 'text', h: 'Question', r: (r) => <div>{r.text}<div className="text-xs text-slate-400">{r.cell}{r.topic ? ` · mapped to ${r.topic}` : ''}</div></div> },
        { k: 'answer', h: 'Answer', r: (r) => <div className="max-w-md">{r.answer ?? <span className="text-slate-400">not processed</span>}</div> }, { k: 'status', h: 'Status', r: (r) => <Badge s={r.status || 'pending'} /> }, { k: 'confidence', h: 'Confidence', r: (r) => <Conf v={r.confidence} /> },
        { k: 'verification', h: 'Verified', r: (r) => r.verification ? (r.verification.passed ? '✅' : '⚠️') : '—' }, { k: 'ev', h: 'Evidence', r: (r) => r.answer_id ? <button className="text-leaf-600 text-sm" onClick={() => setLin(r.answer_id)}>{r.evidence.length} source{r.evidence.length === 1 ? '' : 's'} · lineage</button> : '—' },
        { k: 'approval_status', h: 'Approval', r: (r) => r.answer_id ? <Badge s={r.approval_status} /> : '—' }]} empty="Upload a questionnaire, then run a workflow" /></div>
      {lin && <Lineage id={lin} onClose={() => setLin(null)} onChange={reload} />}
    </Page>)
}
