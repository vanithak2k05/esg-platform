import { Link } from 'react-router-dom'
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts'
import { get } from '../api'
import { Badge, Page, Stat, Table, usePoll, Err } from '../ui'
const PC = { E: '#2f8f5b', S: '#3b82a0', G: '#c28b2c' }
export default function Dashboard() {
  const [s, e1] = usePoll(() => get('/summary'), 4000)
  const [wf] = usePoll(() => get('/workflows'), 3000)
  const [ev] = usePoll(() => get('/eval/latest'), 0)
  const data = (s?.pillars || []).map((p) => ({ name: { E: 'Environmental', S: 'Social', G: 'Governance' }[p.pillar] || p.pillar, value: p.n, key: p.pillar }))
  return (
    <Page title="Dashboard" sub="Live overview of documents, extracted ESG metrics, workflows and measured accuracy.">
      <Err e={e1} />
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4"><Stat label="Documents" value={s?.documents ?? '—'} /><Stat label="Extracted metrics" value={s?.metrics ?? '—'} /><Stat label="Workflows run" value={s?.workflows ?? '—'} /><Stat label="Open conflicts" value={s?.open_conflicts ?? '—'} hint="need human review" /></div>
      <div className="grid lg:grid-cols-3 gap-4">
        <div className="card"><h3 className="font-semibold mb-2">Metrics by pillar</h3>{data.length ? <ResponsiveContainer width="100%" height={220}><PieChart><Pie data={data} dataKey="value" nameKey="name" innerRadius={50} outerRadius={85} label>{data.map((d) => <Cell key={d.key} fill={PC[d.key] || '#999'} />)}</Pie><Tooltip /></PieChart></ResponsiveContainer> : <p className="text-sm text-slate-500">Upload documents and run a workflow.</p>}</div>
        <div className="card lg:col-span-2"><div className="flex justify-between mb-2"><h3 className="font-semibold">Recent workflows</h3><Link to="/app/workflows" className="text-sm text-leaf-600">Run new →</Link></div>
          <Table cols={[{ k: 'id', h: 'ID', r: (r) => <Link className="text-leaf-600" to={`/app/workflows/${r.id}`}>{r.id}</Link> }, { k: 'objective', h: 'Objective', r: (r) => r.objective?.slice(0, 60) }, { k: 'status', h: 'Status', r: (r) => <Badge s={r.status} /> }]} rows={(wf || []).slice(0, 5)} /></div>
      </div>
      <div className="card"><h3 className="font-semibold mb-2">Measured accuracy (ground-truth set)</h3>{ev ? <div className="grid grid-cols-2 md:grid-cols-4 gap-4"><Stat label="Extraction F1" value={ev.extraction.f1} /><Stat label="Auto-fill accuracy" value={ev.autofill.accuracy} hint={`hold-out ${ev.autofill.holdout_questionnaire_C.accuracy}`} /><Stat label="Evidence coverage" value={ev.evidence.coverage} /><Stat label="Validation pass rate" value={ev.validation.pass_rate} /></div> : <p className="text-sm text-slate-500">Not evaluated yet — run <code>python eval/run_eval.py</code>.</p>}</div>
    </Page>)
}
