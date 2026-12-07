import { NavLink, Route, Routes } from 'react-router-dom'
import { useState } from 'react'
import { getKey, setKey } from './api'
import Landing from './pages/Landing'
import Dashboard from './pages/Dashboard'
import Documents from './pages/Documents'
import Workflows from './pages/Workflows'
import WorkflowDetail from './pages/WorkflowDetail'
import Metrics from './pages/Metrics'
import Questionnaires from './pages/Questionnaires'
import Conflicts from './pages/Conflicts'
import Monitoring from './pages/Monitoring'
import Audit from './pages/Audit'
import Reports from './pages/Reports'
import Accuracy from './pages/Accuracy'

const NAV = [['/app', 'Dashboard'], ['/app/documents', 'Documents'], ['/app/workflows', 'Workflows'], ['/app/metrics', 'ESG metrics'], ['/app/questionnaires', 'Questionnaires'],
  ['/app/conflicts', 'Conflicts'], ['/app/reports', 'Reports & compliance'], ['/app/monitoring', 'Agents & monitoring'], ['/app/audit', 'Audit trail'], ['/app/accuracy', 'Accuracy']]

function Shell({ children }) {
  const [k, setK] = useState(getKey())
  return (
    <div className="min-h-screen md:flex">
      <aside className="md:w-60 shrink-0 bg-leaf-900 text-leaf-100 p-4 md:min-h-screen">
        <NavLink to="/" className="block font-display text-xl font-bold text-white mb-6">ESG Intelligence</NavLink>
        <nav className="flex md:block gap-1 overflow-x-auto">
          {NAV.map(([to, l]) => <NavLink key={to} end={to === '/app'} to={to} className={({ isActive }) => `block whitespace-nowrap rounded-lg px-3 py-2 text-sm ${isActive ? 'bg-leaf-600 text-white' : 'hover:bg-leaf-700'}`}>{l}</NavLink>)}
        </nav>
        <div className="mt-6 text-xs"><label className="block mb-1 text-leaf-200">API key (if enabled)</label>
          <input className="w-full rounded bg-leaf-700 px-2 py-1 text-white" type="password" value={k} onChange={(e) => { setK(e.target.value); setKey(e.target.value) }} placeholder="X-API-Key" /></div>
      </aside>
      <main className="flex-1 p-4 md:p-8 max-w-[1400px]">{children}</main>
    </div>)
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route path="/app/*" element={<Shell><Routes>
        <Route index element={<Dashboard />} /><Route path="documents" element={<Documents />} /><Route path="workflows" element={<Workflows />} />
        <Route path="workflows/:id" element={<WorkflowDetail />} /><Route path="metrics" element={<Metrics />} /><Route path="questionnaires" element={<Questionnaires />} />
        <Route path="conflicts" element={<Conflicts />} /><Route path="monitoring" element={<Monitoring />} /><Route path="audit" element={<Audit />} />
        <Route path="reports" element={<Reports />} /><Route path="accuracy" element={<Accuracy />} />
      </Routes></Shell>} />
    </Routes>)
}
