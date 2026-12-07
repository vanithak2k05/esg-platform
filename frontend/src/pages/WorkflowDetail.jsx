import { useState } from 'react'
import { useParams } from 'react-router-dom'
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { download, get, post } from '../api'
import { Badge, Err, Page, Stat, Table, usePoll, fmt } from '../ui'
export default function WorkflowDetail() {
  const { id } = useParams()
  const [wf, err, reload] = usePoll(() => get(`/workflows/${id}`), 1500, [id])
  const [open, setOpen] = useState(null)
  if (!wf) return <Err e={err} />
  const runs = wf.runs || []
  const t0 = runs.length ? Math.min(...runs.map((r) => new Date(r.started_at).getTime())) : 0
  const tEnd = Math.max(1, ...runs.map((r) => new Date(r.finished_at || Date.now()).getTime() - t0))
  const done = wf.completed_tasks.filter((t) => t !== 'plan').length
  const total = wf.plan?.length || 0
  const byAgent = Object.values(runs.reduce((a, r) => { a[r.agent] = a[r.agent] || { agent: r.agent, ms: 0 }; a[r.agent].ms += r.duration_ms || 0; return a }, {}))
  return (
    <Page title={`Workflow ${wf.id}`} sub={wf.objective}
      actions={<>{wf.status === 'failed' && <button className="btn" onClick={async () => { await post(`/workflows/${id}/resume`); reload() }}>Resume from failed step</button>}
        {wf.status === 'completed' && ['pdf', 'html', 'json'].map((f) => <button key={f} className="btn-ghost" onClick={() => download(`/workflows/${id}/report.${f}`, `esg_report_${id}.${f}`)}>Report .{f}</button>)}</>}>
      <div className="grid grid-cols-2 md:grid-cols-5 gap-4"><Stat label="Status" value={<Badge s={wf.status} />} /><Stat label="Progress" value={`${done}/${total}`} /><Stat label="Agent runs" value={runs.length} hint={`${runs.filter((r) => r.status === 'failed').length} failed attempts`} />
        <Stat label="LLM calls" value={wf.llm.length} hint={`${wf.llm.reduce((a, c) => a + c.tokens_in + c.tokens_out, 0)} tokens`} /><Stat label="LLM cost" value={`$${wf.cost_usd}`} hint={wf.llm.length ? '' : 'deterministic mode (no LLM calls)'} /></div>
      {wf.error && <div className="rounded-lg bg-red-50 border border-red-200 p-3 text-sm text-red-800"><b>Workflow failed:</b> {wf.error}<div className="text-xs mt-1">Completed steps are checkpointed — resuming skips them.</div></div>}
      <div className="card"><h3 className="font-semibold mb-3">Plan (chosen dynamically by the Planner)</h3><div className="flex flex-wrap gap-2">{(wf.plan || []).map((t) => <div key={t.id} className={`rounded-lg border px-3 py-2 text-sm ${wf.completed_tasks.includes(t.id) ? 'bg-green-50 border-green-300' : 'bg-white border-leaf-200'}`} title={t.why}><div className="font-medium">{t.id}</div><div className="text-xs text-slate-600">{t.agent}</div></div>)}</div></div>
      <div className="card"><h3 className="font-semibold mb-3">Execution timeline</h3><div className="space-y-1">{runs.map((r) => { const s = new Date(r.started_at).getTime() - t0; const w = Math.max(((r.duration_ms || 300) / tEnd) * 100, 1.5)
        return <div key={r.id} className="flex items-center gap-2 text-xs"><div className="w-44 truncate">{r.agent}{r.attempt > 1 ? ` (try ${r.attempt})` : ''}</div><div className="relative flex-1 h-4 bg-slate-100 rounded"><div className={`absolute h-4 rounded ${r.status === 'failed' ? 'bg-red-500' : r.status === 'running' ? 'bg-blue-500 animate-pulse' : 'bg-leaf-500'}`} style={{ left: `${(s / tEnd) * 100}%`, width: `${w}%` }} /></div><div className="w-16 text-right">{r.duration_ms ? `${Math.round(r.duration_ms)}ms` : '…'}</div></div> })}</div></div>
      <div className="grid lg:grid-cols-2 gap-4">
        <div className="card"><h3 className="font-semibold mb-2">Time per agent (ms)</h3><ResponsiveContainer width="100%" height={220}><BarChart data={byAgent} layout="vertical"><XAxis type="number" /><YAxis type="category" dataKey="agent" width={130} tick={{ fontSize: 11 }} /><Tooltip /><Bar dataKey="ms" fill="#2f8f5b" /></BarChart></ResponsiveContainer></div>
        <div className="card"><h3 className="font-semibold mb-2">Tool calls ({wf.tools.length})</h3><div className="max-h-56 overflow-auto"><Table cols={[{ k: 'agent', h: 'Agent' }, { k: 'tool', h: 'Tool' }, { k: 'target', h: 'Target', r: (r) => String(r.target).slice(0, 40) }, { k: 'status', h: 'Status', r: (r) => <Badge s={r.status === 'ok' ? 'success' : 'failed'} /> }, { k: 'latency_ms', h: 'ms' }]} rows={wf.tools} /></div></div>
      </div>
      <div className="card"><h3 className="font-semibold mb-2">Agent traces</h3><Table rows={runs} cols={[{ k: 'seq', h: '#' }, { k: 'agent', h: 'Agent' }, { k: 'task', h: 'Task' }, { k: 'attempt', h: 'Try' }, { k: 'status', h: 'Status', r: (r) => <Badge s={r.status} /> }, { k: 'duration_ms', h: 'ms' },
        { k: 'out', h: 'Input / output / error', r: (r) => <div><button className="text-leaf-600 text-xs" onClick={() => setOpen(open === r.id ? null : r.id)}>{open === r.id ? 'hide' : 'show'}</button>{open === r.id && <pre className="text-xs bg-slate-50 p-2 rounded mt-1 max-w-xl overflow-auto max-h-60">{JSON.stringify({ input: r.input, output: r.output, error: r.error }, null, 1)}</pre>}{r.error && open !== r.id && <div className="text-xs text-red-700">{r.error.slice(0, 90)}</div>}</div> }]} /></div>
      {wf.llm.length > 0 && <div className="card"><h3 className="font-semibold mb-2">LLM calls</h3><Table rows={wf.llm} cols={[{ k: 'agent', h: 'Agent' }, { k: 'purpose', h: 'Purpose' }, { k: 'model', h: 'Model' }, { k: 'tokens_in', h: 'In' }, { k: 'tokens_out', h: 'Out' }, { k: 'latency_ms', h: 'ms', r: (r) => fmt(Math.round(r.latency_ms)) }, { k: 'cost_usd', h: 'Cost' }, { k: 'status', h: 'Status' }]} /></div>}
    </Page>)
}
