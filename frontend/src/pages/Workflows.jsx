import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { get, post } from '../api'
import { Badge, Err, Page, Table, usePoll } from '../ui'
const FW = ['BRSR', 'GRI', 'IFRS_S2', 'ESRS']
export default function Workflows() {
  const nav = useNavigate()
  const [wfs, e0, reload] = usePoll(() => get('/workflows'), 2000)
  const [qs] = usePoll(() => get('/questionnaires'), 0)
  const [docs] = usePoll(() => get('/documents'), 0)
  const [obj, setObj] = useState('Auto-fill the questionnaire and assess ESG compliance for FY2023-24')
  const [sel, setSel] = useState([]); const [fw, setFw] = useState([]); const [web, setWeb] = useState(false); const [urls, setUrls] = useState('')
  const [chaos, setChaos] = useState(false); const [agent, setAgent] = useState('calculation'); const [times, setTimes] = useState(3)
  const [jur, setJur] = useState('IN'); const [listed, setListed] = useState(true); const [period, setPeriod] = useState(''); const [err, setErr] = useState(null); const [busy, setBusy] = useState(false)
  const run = async () => {
    setBusy(true); setErr(null)
    try {
      const body = { objective: obj, questionnaire_ids: sel, frameworks: fw.length ? fw : null, use_web: web, urls: urls.split('\n').map((x) => x.trim()).filter(Boolean), jurisdiction: jur, listed, period: period || null,
        ifrs_s2_adopted: fw.includes('IFRS_S2'), eu_nexus: fw.includes('ESRS'), inject_failure: chaos ? { agent, times: Number(times) } : null }
      const r = await post('/workflows', body); nav(`/app/workflows/${r.id}`)
    } catch (e) { setErr(e) } finally { setBusy(false) }
  }
  const tog = (arr, set, v) => set(arr.includes(v) ? arr.filter((x) => x !== v) : [...arr, v])
  return (
    <Page title="Workflows" sub="Give the platform an ESG objective. The Planner chooses the tasks; the Orchestrator runs the agents, retries failures and can resume from the failed step.">
      <div className="card space-y-4">
        <div><label className="text-xs">Objective</label><textarea className="input" rows={2} value={obj} onChange={(e) => setObj(e.target.value)} /></div>
        <div className="grid md:grid-cols-3 gap-4">
          <div><div className="text-xs mb-1">Questionnaires to fill ({docs?.length ?? 0} documents available)</div>{(qs || []).length === 0 && <p className="text-sm text-slate-500">None uploaded (see Questionnaires)</p>}{(qs || []).map((q) => <label key={q.id} className="flex gap-2 text-sm"><input type="checkbox" checked={sel.includes(q.id)} onChange={() => tog(sel, setSel, q.id)} />{q.filename} <span className="text-slate-500">({q.n_questions})</span></label>)}</div>
          <div><div className="text-xs mb-1">Frameworks (none = infer from objective / all)</div>{FW.map((f) => <label key={f} className="flex gap-2 text-sm"><input type="checkbox" checked={fw.includes(f)} onChange={() => tog(fw, setFw, f)} />{f.replace('_', ' ')}</label>)}
            <div className="flex gap-2 mt-2"><input className="input" style={{ width: 70 }} value={jur} onChange={(e) => setJur(e.target.value)} title="jurisdiction" /><label className="flex gap-1 text-sm items-center"><input type="checkbox" checked={listed} onChange={(e) => setListed(e.target.checked)} />listed</label><input className="input" placeholder="period e.g. FY2023-24" value={period} onChange={(e) => setPeriod(e.target.value)} /></div></div>
          <div className="space-y-2"><label className="flex gap-2 text-sm"><input type="checkbox" checked={web} onChange={(e) => setWeb(e.target.checked)} />Web research for evidence gaps</label>
            <textarea className="input" rows={2} placeholder="Optional URLs to scrape (one per line)" value={urls} onChange={(e) => setUrls(e.target.value)} />
            <div className="rounded-lg border border-amber-300 bg-amber-50 p-2 text-sm"><label className="flex gap-2"><input type="checkbox" checked={chaos} onChange={(e) => setChaos(e.target.checked)} />Fault injection (chaos test)</label>{chaos && <div className="flex gap-2 mt-2"><select className="input" value={agent} onChange={(e) => setAgent(e.target.value)}>{['document_extraction', 'rag', 'calculation', 'esg_mapping', 'compliance', 'verification'].map((a) => <option key={a}>{a}</option>)}</select><input className="input" style={{ width: 70 }} type="number" min="1" max="5" value={times} onChange={(e) => setTimes(e.target.value)} /></div>}
              {chaos && <p className="text-xs mt-1">Fails that agent {times}× (retries = 2, so ≥3 fails the workflow). Then press <b>Resume</b>.</p>}</div></div>
        </div>
        <Err e={err} /><button className="btn" disabled={busy} onClick={run}>{busy ? 'Starting…' : 'Run workflow'}</button>
      </div>
      <Err e={e0} />
      <div className="card"><Table rows={wfs || []} cols={[{ k: 'id', h: 'Workflow', r: (r) => <Link className="text-leaf-600 font-medium" to={`/app/workflows/${r.id}`}>{r.id}</Link> }, { k: 'objective', h: 'Objective', r: (r) => r.objective?.slice(0, 70) }, { k: 'status', h: 'Status', r: (r) => <Badge s={r.status} /> },
        { k: 'p', h: 'Progress', r: (r) => `${r.completed_tasks.filter((t) => t !== 'plan').length}/${r.plan?.length ?? '?'} tasks` }, { k: 'created_at', h: 'Started', r: (r) => new Date(r.created_at).toLocaleString() }, { k: 'x', h: '', r: (r) => r.status === 'failed' && <button className="btn-ghost" onClick={async () => { await post(`/workflows/${r.id}/resume`); reload() }}>Resume</button> }]} /></div>
    </Page>)
}
