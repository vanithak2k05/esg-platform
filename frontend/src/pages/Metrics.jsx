import { useMemo, useState } from 'react'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { get } from '../api'
import { Conf, Err, Page, Table, usePoll, fmt } from '../ui'
const TABS = { E: 'Environmental', S: 'Social', G: 'Governance' }
export default function Metrics() {
  const [rows, err] = usePoll(() => get('/metrics'), 5000)
  const [pillar, setPillar] = useState('E'); const [sel, setSel] = useState(''); const [q, setQ] = useState('')
  const list = useMemo(() => (rows || []).filter((r) => r.pillar === pillar && (!q || (r.metric + r.facility + r.filename).toLowerCase().includes(q.toLowerCase()))), [rows, pillar, q])
  const metrics = [...new Set(list.map((r) => r.metric))]
  const cur = sel && metrics.includes(sel) ? sel : metrics[0]
  const chart = useMemo(() => { const m = {}; list.filter((r) => r.metric === cur).forEach((r) => { const k = `${r.year || '?'}`; m[k] = m[k] || { year: k }; m[k][`${r.facility || 'company'}${r.basis === 'estimated' ? ' (est.)' : ''}`] = r.norm_value }); return Object.values(m).sort((a, b) => a.year.localeCompare(b.year)) }, [list, cur])
  const series = [...new Set(chart.flatMap((c) => Object.keys(c).filter((k) => k !== 'year')))]
  const colors = ['#2f8f5b', '#3b82a0', '#c28b2c', '#8b5cf6', '#e11d48']
  return (
    <Page title="ESG metrics" sub="Normalised metrics extracted from the uploaded documents, with unit conversion, year, facility, source reference and confidence. Values shown in canonical units.">
      <div className="flex gap-2">{Object.entries(TABS).map(([k, l]) => <button key={k} className={k === pillar ? 'btn' : 'btn-ghost'} onClick={() => { setPillar(k); setSel('') }}>{l}</button>)}<input className="input max-w-xs ml-auto" placeholder="Filter…" value={q} onChange={(e) => setQ(e.target.value)} /></div>
      <Err e={err} />
      {metrics.length > 0 && <div className="card"><div className="flex items-center gap-3 mb-2"><h3 className="font-semibold">Trend / facility comparison</h3><select className="input max-w-xs" value={cur} onChange={(e) => setSel(e.target.value)}>{metrics.map((m) => <option key={m}>{m}</option>)}</select></div>
        <ResponsiveContainer width="100%" height={260}><BarChart data={chart}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="year" /><YAxis tickFormatter={(v) => v.toLocaleString()} /><Tooltip formatter={(v) => v.toLocaleString()} /><Legend />{series.map((s, i) => <Bar key={s} dataKey={s} fill={colors[i % 5]} />)}</BarChart></ResponsiveContainer></div>}
      <div className="card"><Table rows={list} cols={[{ k: 'metric', h: 'Metric' }, { k: 'value', h: 'As reported', r: (r) => `${fmt(r.value)} ${r.unit}` }, { k: 'norm_value', h: 'Normalised', r: (r) => `${fmt(r.norm_value)} ${r.norm_unit}` }, { k: 'year', h: 'Year' }, { k: 'facility', h: 'Facility' }, { k: 'basis', h: 'Basis' },
        { k: 'filename', h: 'Source', r: (r) => <div>{r.filename}<div className="text-xs text-slate-500">{r.ref} · {r.source_type}</div></div> }, { k: 'confidence', h: 'Confidence', r: (r) => <Conf v={r.confidence} /> }]} empty="No metrics yet — upload documents and run a workflow" /></div>
    </Page>)
}
