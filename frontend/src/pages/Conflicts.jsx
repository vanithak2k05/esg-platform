import { useState } from 'react'
import { get, post } from '../api'
import { Badge, Err, Page, usePoll, fmt } from '../ui'
export default function Conflicts() {
  const [rows, e0, reload] = usePoll(() => get('/conflicts'), 4000)
  const [comment, setComment] = useState({}); const [pick, setPick] = useState({}); const [err, setErr] = useState(null)
  const resolve = async (c) => { setErr(null); try { await post(`/conflicts/${c.id}/resolve`, { metric_id: pick[c.id], comment: comment[c.id] || '', actor: 'reviewer' }); reload() } catch (e) { setErr(e) } }
  return (
    <Page title="Conflicts" sub="Mismatched values across period, boundary, unit and actual-vs-estimated. The platform never silently picks one: conflicted metrics are withheld from answers and calculations until a reviewer chooses a value and justifies it.">
      <Err e={err || e0} />
      {(rows || []).length === 0 && <div className="card text-sm text-slate-500">No conflicts detected yet.</div>}
      {(rows || []).map((c) => <div key={c.id} className="card space-y-3">
        <div className="flex gap-2 items-center"><h3 className="font-semibold">{c.metric} {c.facility ? `· ${c.facility}` : ''} {c.year ? `· ${c.year}` : ''}</h3><Badge s={c.severity} /><Badge s={c.status} /><span className="text-xs text-slate-500">{c.kind} · {c.workflow_id}</span></div>
        <div className="grid md:grid-cols-2 gap-2">{c.values.map((v, i) => <label key={i} className={`border rounded-lg p-3 text-sm ${pick[c.id] === v.metric_id ? 'border-leaf-600 bg-leaf-50' : 'border-leaf-200'} ${!v.metric_id ? 'opacity-60' : ''}`}><input type="radio" disabled={c.status === 'resolved' || !v.metric_id} name={c.id} className="mr-2" onChange={() => setPick({ ...pick, [c.id]: v.metric_id })} />
          <b>{fmt(v.value)} {v.unit}</b> <span className="text-slate-500">({v.basis}{v.boundary ? `, ${v.boundary}` : ''})</span><div className="text-xs text-slate-600">{v.document} · {v.ref} · {v.source_type}</div></label>)}</div>
        <p className="text-sm bg-amber-50 border border-amber-200 rounded p-2"><b>Evidence request:</b> {c.evidence_request}</p>
        {c.status === 'resolved' ? <p className="text-sm text-green-800">Resolved by {c.resolution?.actor}: {c.resolution?.comment}</p> : <div className="flex gap-2"><input className="input" placeholder="Justification (required)" value={comment[c.id] || ''} onChange={(e) => setComment({ ...comment, [c.id]: e.target.value })} /><button className="btn" disabled={!pick[c.id]} onClick={() => resolve(c)}>Resolve</button></div>}
      </div>)}
    </Page>)
}
