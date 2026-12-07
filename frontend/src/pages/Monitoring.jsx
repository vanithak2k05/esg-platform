import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { get, post } from '../api'
import { Badge, Page, Stat, Table, usePoll, Err } from '../ui'
export default function Monitoring() {
  const [agents, e0, reload] = usePoll(() => get('/agents'), 2500)
  const [m, e1] = usePoll(() => get('/monitoring'), 2500)
  return (
    <Page title="Agents & monitoring" sub="Dynamic agent registry (I/O schemas, tools, live status, enable/disable) plus cost, latency and error monitoring across all workflows.">
      <Err e={e0 || e1} />
      {m && <div className="grid grid-cols-2 md:grid-cols-5 gap-4"><Stat label="LLM calls" value={m.llm.calls} hint={m.llm_enabled ? 'LLM enabled' : 'deterministic mode'} /><Stat label="Tokens in/out" value={`${m.llm.tokens_in}/${m.llm.tokens_out}`} /><Stat label="LLM cost" value={`$${(m.llm.cost_usd || 0).toFixed(4)}`} /><Stat label="LLM errors" value={m.llm.errors || 0} /><Stat label="Failed agent attempts" value={m.errors.length} /></div>}
      {m && <div className="grid lg:grid-cols-2 gap-4"><div className="card"><h3 className="font-semibold mb-2">Runs and failures per agent</h3><ResponsiveContainer width="100%" height={260}><BarChart data={m.agents}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="agent" tick={{ fontSize: 10 }} interval={0} angle={-25} height={60} textAnchor="end" /><YAxis allowDecimals={false} /><Tooltip /><Legend /><Bar dataKey="runs" fill="#2f8f5b" /><Bar dataKey="failures" fill="#dc2626" /></BarChart></ResponsiveContainer></div>
        <div className="card"><h3 className="font-semibold mb-2">Average latency per agent (ms)</h3><ResponsiveContainer width="100%" height={260}><BarChart data={m.agents.map((a) => ({ ...a, avg_ms: Math.round(a.avg_ms || 0) }))}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="agent" tick={{ fontSize: 10 }} interval={0} angle={-25} height={60} textAnchor="end" /><YAxis /><Tooltip /><Bar dataKey="avg_ms" fill="#3b82a0" /></BarChart></ResponsiveContainer></div></div>}
      <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-4">{(agents || []).map((a) => <div key={a.name} className="card space-y-2">
        <div className="flex justify-between items-start"><h3 className="font-semibold">{a.name}</h3><Badge s={a.status} /></div><p className="text-sm text-slate-600">{a.description}</p>
        <details className="text-xs"><summary className="cursor-pointer text-leaf-600">I/O schema & tools</summary><pre className="bg-slate-50 p-2 rounded mt-1 overflow-auto">{JSON.stringify({ input: a.input_schema, output: a.output_schema, tools: a.tools }, null, 1)}</pre></details>
        <div className="text-xs text-slate-500">{a.runs} runs · {a.failures} failures · avg {a.avg_ms ?? '—'}ms{a.last_error ? ` · last error: ${a.last_error.slice(0, 60)}` : ''}</div>
        <label className="text-sm flex gap-2 items-center"><input type="checkbox" checked={a.enabled} onChange={async (e) => { await post(`/agents/${a.name}/enabled?enabled=${e.target.checked}`); reload() }} />enabled</label></div>)}</div>
      {m && <div className="card"><h3 className="font-semibold mb-2">Recent errors</h3><Table rows={m.errors} cols={[{ k: 'started_at', h: 'When', r: (r) => r.started_at.slice(0, 19) }, { k: 'agent', h: 'Agent' }, { k: 'task', h: 'Task' }, { k: 'attempt', h: 'Try' }, { k: 'error', h: 'Error' }, { k: 'workflow_id', h: 'Workflow' }]} empty="No errors recorded" /></div>}
    </Page>)
}
