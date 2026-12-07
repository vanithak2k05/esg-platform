import { Link } from 'react-router-dom'
import { usePoll } from '../ui'
import { get } from '../api'
const AGENTS = [['Orchestrator', 'Dispatches tasks, retries, checkpoints, resumes after failure'], ['Planner', 'Builds a dynamic plan from the objective and inputs'], ['Research', 'Finds evidence gaps against frameworks'], ['Web Search', 'Searches public sustainability sources'],
  ['Web Scraping', 'robots.txt-aware, rate-limited, JS fallback'], ['Document Extraction', 'PDF / OCR / Excel / Word to normalised metrics'], ['ESG Mapping', 'Semantic questionnaire auto-fill'], ['RAG', 'Hybrid retrieval, primary vs secondary, duplicate detection'],
  ['Calculation', 'Deterministic Scope 1/2/3 and intensity, no LLM maths'], ['Compliance', 'Missing disclosure vs non-compliance after applicability checks'], ['Verification', 'Independent re-checks of every answer'], ['Report Generation', 'HTML / PDF / JSON with full lineage']]
export default function Landing() {
  const [h] = usePoll(() => get('/health'), 0)
  return (
    <div>
      <header className="bg-leaf-900 text-white"><div className="max-w-6xl mx-auto px-6 py-20">
        <p className="text-leaf-200 text-sm uppercase tracking-widest">Autonomous multi-agent ESG reporting</p>
        <h1 className="font-display text-4xl md:text-6xl font-bold mt-3 max-w-3xl leading-tight">Every ESG answer, traced back to its evidence.</h1>
        <p className="mt-5 text-leaf-100 max-w-2xl text-lg">Upload sustainability documents, auto-fill questionnaires, calculate emissions deterministically, surface conflicting numbers instead of hiding them, and audit how every answer was produced.</p>
        <div className="mt-8 flex gap-3"><Link to="/app" className="btn">Open dashboard</Link><Link to="/app/documents" className="btn-ghost !bg-transparent !text-white !border-leaf-200">Upload documents</Link></div>
        {h && <p className="mt-6 text-xs text-leaf-200">Backend online · {h.agents} agents registered · LLM {h.llm_enabled ? 'enabled' : 'not configured (deterministic mode)'}</p>}
      </div></header>
      <section className="max-w-6xl mx-auto px-6 py-14">
        <h2 className="font-display text-2xl font-bold">Three flaws it removes</h2>
        <div className="grid md:grid-cols-3 gap-4 mt-5">{[['Scattered evidence', 'PDF, Excel (merged/hidden/formula), Word and scanned files are normalised to value, unit, year, facility, page/cell and confidence.'], ['Untrustworthy numbers', 'Unit-normalised values, versioned emission factors and conflict detection that never silently picks a value.'], ['Blind compliance', 'Applicability and materiality checks separate a missing disclosure from a true non-compliance.']].map(([t, d]) => <div key={t} className="card"><h3 className="font-semibold">{t}</h3><p className="text-sm text-slate-600 mt-2">{d}</p></div>)}</div>
        <h2 className="font-display text-2xl font-bold mt-12">Twelve cooperating agents</h2>
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3 mt-5">{AGENTS.map(([n, d], i) => <div key={n} className="card !p-4"><div className="text-xs text-leaf-600 font-semibold">AGENT {i + 1}</div><div className="font-semibold">{n}</div><div className="text-sm text-slate-600">{d}</div></div>)}</div>
      </section>
    </div>)
}
