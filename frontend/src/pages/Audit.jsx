import { useState } from 'react'
import { get } from '../api'
import { Err, Page, Table, usePoll } from '../ui'
export default function Audit() {
  const [wf, setWf] = useState('')
  const [rows, err] = usePoll(() => get(`/audit${wf ? `?workflow_id=${wf}` : ''}`), 4000, [wf])
  const [wfs] = usePoll(() => get('/workflows'), 0)
  return (
    <Page title="Audit trail" sub="Append-only log of uploads, extractions, calculations, conflicts, approvals and workflow lifecycle events.">
      <select className="input max-w-sm" value={wf} onChange={(e) => setWf(e.target.value)}><option value="">All workflows</option>{(wfs || []).map((w) => <option key={w.id} value={w.id}>{w.id}</option>)}</select><Err e={err} />
      <div className="card"><Table rows={rows || []} cols={[{ k: 'at', h: 'Time', r: (r) => r.at.slice(0, 19).replace('T', ' ') }, { k: 'actor', h: 'Actor' }, { k: 'entity_type', h: 'Entity' }, { k: 'event', h: 'Event' }, { k: 'entity_id', h: 'ID' }, { k: 'detail', h: 'Detail', r: (r) => <span className="text-xs text-slate-600">{String(r.detail ?? '').slice(0, 140)}</span> }]} /></div>
    </Page>)
}
