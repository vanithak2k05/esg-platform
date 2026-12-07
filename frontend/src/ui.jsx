import { useEffect, useRef, useState } from 'react'
export const fmt = (v) => (typeof v === 'number' ? v.toLocaleString(undefined, { maximumFractionDigits: 4 }) : v ?? '—')
const COLORS = { answered: 'bg-green-100 text-green-800', completed: 'bg-green-100 text-green-800', success: 'bg-green-100 text-green-800', processed: 'bg-green-100 text-green-800', compliant: 'bg-green-100 text-green-800', approved: 'bg-green-100 text-green-800', resolved: 'bg-green-100 text-green-800',
  running: 'bg-blue-100 text-blue-800', queued: 'bg-blue-100 text-blue-800', uploaded: 'bg-slate-100 text-slate-700', idle: 'bg-slate-100 text-slate-700', pending: 'bg-slate-100 text-slate-700',
  conflict: 'bg-amber-100 text-amber-800', needs_review: 'bg-amber-100 text-amber-800', partial: 'bg-amber-100 text-amber-800', open: 'bg-amber-100 text-amber-800', escalated: 'bg-red-100 text-red-800', unverified_conflict: 'bg-amber-100 text-amber-800',
  insufficient: 'bg-rose-100 text-rose-800', failed: 'bg-red-100 text-red-800', error: 'bg-red-100 text-red-800', rejected: 'bg-red-100 text-red-800', non_compliance: 'bg-red-100 text-red-800', missing_disclosure: 'bg-rose-100 text-rose-800',
  not_applicable: 'bg-slate-100 text-slate-600', not_material: 'bg-slate-100 text-slate-600', disabled: 'bg-slate-200 text-slate-600', high: 'bg-red-100 text-red-800', medium: 'bg-amber-100 text-amber-800', low: 'bg-slate-100 text-slate-700' }
export const Badge = ({ s }) => <span className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium ${COLORS[s] || 'bg-slate-100 text-slate-700'}`}>{String(s).replaceAll('_', ' ')}</span>
export const Conf = ({ v }) => v == null ? <span className="text-slate-400">—</span> : (
  <div className="flex items-center gap-2" title={`confidence ${v}`}><div className="h-1.5 w-16 rounded bg-slate-200"><div className={`h-1.5 rounded ${v >= 0.8 ? 'bg-green-600' : v >= 0.5 ? 'bg-amber-500' : 'bg-red-500'}`} style={{ width: `${Math.round(v * 100)}%` }} /></div><span className="text-xs">{Math.round(v * 100)}%</span></div>)
export const Page = ({ title, sub, actions, children }) => (
  <div className="space-y-5"><div className="flex items-start justify-between gap-4"><div><h1 className="font-display text-2xl font-bold">{title}</h1>{sub && <p className="text-sm text-slate-600 mt-1 max-w-3xl">{sub}</p>}</div><div className="flex gap-2">{actions}</div></div>{children}</div>)
export const Stat = ({ label, value, hint }) => <div className="card"><div className="text-xs uppercase tracking-wide text-leaf-700">{label}</div><div className="font-display text-3xl font-bold mt-1">{value}</div>{hint && <div className="text-xs text-slate-500 mt-1">{hint}</div>}</div>
export const Err = ({ e }) => e ? <div className="rounded-lg bg-red-50 border border-red-200 text-red-800 text-sm p-3">{String(e.message || e)}</div> : null
export function usePoll(fn, ms = 2000, deps = []) {
  const [data, setData] = useState(null); const [err, setErr] = useState(null); const ref = useRef(fn); ref.current = fn
  const reload = () => ref.current().then((d) => { setData(d); setErr(null) }).catch(setErr)
  useEffect(() => { reload(); if (!ms) return; const t = setInterval(reload, ms); return () => clearInterval(t) }, deps) // eslint-disable-line
  return [data, err, reload]
}
export const Table = ({ cols, rows, empty = 'No data yet' }) => (
  <div className="overflow-x-auto"><table className="w-full"><thead><tr>{cols.map((c) => <th key={c.k} className="th">{c.h}</th>)}</tr></thead><tbody>
    {rows.length === 0 ? <tr><td className="td text-slate-500" colSpan={cols.length}>{empty}</td></tr> : rows.map((r, i) => <tr key={r.id || i}>{cols.map((c) => <td key={c.k} className="td">{c.r ? c.r(r) : fmt(r[c.k])}</td>)}</tr>)}</tbody></table></div>)
