import { useState } from 'react'
import { download, get } from '../api'
import { Badge, Err, Page, Table, usePoll, fmt } from '../ui'
export default function Reports() {
  const [wfs] = usePoll(() => get('/workflows'), 4000)
  const done = (wfs || []).filter((w) => w.status === 'completed')
  const [sel, setSel] = useState(''); const id = sel || done[0]?.id
  const [res, err] = usePoll(() => (id ? get(`/workflows/${id}/results`) : Promise.resolve(null)), 0, [id])
  const comp = res?.compliance || []; const counts = comp.reduce((c, r) => ({ ...c, [r.status]: (c[r.status] || 0) + 1 }), {})
  return (
    <Page title="Reports & compliance" sub="Deterministic calculations with referenced emission factors, and a framework mapping that separates a missing disclosure from a non-compliance finding." actions={id && ['pdf', 'html', 'json'].map((f) => <button key={f} className="btn" onClick={() => download(`/workflows/${id}/report.${f}`, `esg_report_${id}.${f}`)}>Download .{f}</button>)}>
      <select className="input max-w-sm" value={id || ''} onChange={(e) => setSel(e.target.value)}>{done.map((w) => <option key={w.id} value={w.id}>{w.id} — {w.objective?.slice(0, 40)}</option>)}</select><Err e={err} />
      {!id && <div className="card text-sm text-slate-500">Complete a workflow to see reports.</div>}
      {res && <>
        <div className="card"><h3 className="font-semibold mb-2">Calculations</h3><Table rows={res.calculations} cols={[{ k: 'kind', h: 'KPI' }, { k: 'result', h: 'Result', r: (r) => `${fmt(r.result)} ${r.unit}` }, { k: 'formula', h: 'Formula' }, { k: 'factor_ref', h: 'Emission factors', r: (r) => r.factor_ref.join(', ') },
          { k: 'steps', h: 'Inputs', r: (r) => <details><summary className="cursor-pointer text-leaf-600 text-xs">{r.steps.length} steps</summary><pre className="text-xs max-w-md max-h-52 overflow-auto bg-slate-50 p-2">{JSON.stringify(r.steps, null, 1)}</pre></details> }]} /><p className="text-xs text-slate-500 mt-2">Factors are reference values flagged <code>verified: false</code> — confirm against the current official publication before external reporting.</p></div>
        <div className="card"><div className="flex gap-2 flex-wrap items-center mb-2"><h3 className="font-semibold mr-2">Compliance</h3>{Object.entries(counts).map(([k, v]) => <span key={k}><Badge s={k} /> {v}</span>)}</div>
          <Table rows={comp} cols={[{ k: 'framework', h: 'Framework' }, { k: 'requirement_id', h: 'Requirement' }, { k: 'title', h: 'Disclosure' }, { k: 'status', h: 'Status', r: (r) => <Badge s={r.status} /> },
            { k: 'detail', h: 'Why', r: (r) => <span className="text-xs text-slate-600">{r.detail.why || (r.detail.violations?.length ? r.detail.violations.map((v) => `${v.rule}: observed ${v.observed}`).join('; ') : `found: ${(r.detail.metrics_found || []).join(', ') || '—'}${r.detail.metrics_missing?.length ? ` · missing: ${r.detail.metrics_missing.join(', ')}` : ''}${r.detail.policies_missing?.length ? ` · policy not evidenced: ${r.detail.policies_missing.join(', ')}` : ''}`)}</span> }]} /></div></>}
    </Page>)
}
