import { useRef, useState } from 'react'
import { del, get, upload } from '../api'
import { Badge, Err, Page, Table, usePoll } from '../ui'
export default function Documents() {
  const [docs, e0, reload] = usePoll(() => get('/documents'), 3000)
  const [err, setErr] = useState(null); const [busy, setBusy] = useState(false)
  const [st, setSt] = useState('primary'); const [co, setCo] = useState(''); const f = useRef()
  const go = async () => {
    const files = f.current.files; if (!files.length) return setErr(new Error('choose at least one file'))
    const fd = new FormData(); [...files].forEach((x) => fd.append('files', x)); fd.append('source_type', st); fd.append('company', co)
    setBusy(true); setErr(null)
    try { await upload('/documents', fd); f.current.value = ''; reload() } catch (e) { setErr(e) } finally { setBusy(false) }
  }
  return (
    <Page title="Documents" sub="Upload PDF (digital or scanned), Word, Excel, CSV, HTML, text or images. Documents are extracted when a workflow runs. Mark press releases / web pages as secondary evidence.">
      <div className="card grid md:grid-cols-[1fr_160px_200px_auto] gap-3 items-end">
        <div><label className="text-xs">Files</label><input ref={f} type="file" multiple className="input" accept=".pdf,.docx,.xlsx,.xlsm,.csv,.txt,.md,.html,.png,.jpg,.jpeg,.tif,.tiff" /></div>
        <div><label className="text-xs">Evidence type</label><select className="input" value={st} onChange={(e) => setSt(e.target.value)}><option value="primary">Primary</option><option value="secondary">Secondary</option></select></div>
        <div><label className="text-xs">Company (optional)</label><input className="input" value={co} onChange={(e) => setCo(e.target.value)} /></div>
        <button className="btn" disabled={busy} onClick={go}>{busy ? 'Uploading…' : 'Upload'}</button>
      </div>
      <Err e={err || e0} />
      <div className="card"><Table rows={docs || []} cols={[{ k: 'filename', h: 'File' }, { k: 'kind', h: 'Classified as', r: (r) => r.kind?.replaceAll('_', ' ') || '—' }, { k: 'status', h: 'Status', r: (r) => <Badge s={r.status} /> },
        { k: 'source_type', h: 'Evidence', r: (r) => r.source_type }, { k: 'period', h: 'Period' }, { k: 'n_metrics', h: 'Metrics' }, { k: 'n_chunks', h: 'Chunks' },
        { k: 'ocr', h: 'OCR', r: (r) => (r.meta?.ocr_used ? `yes (${Math.round((r.meta.ocr_confidence || 0) * 100)}%)` : '—') }, { k: 'warn', h: 'Notes', r: (r) => (r.meta?.warnings || []).join('; ') || (r.meta?.error ?? '') },
        { k: 'x', h: '', r: (r) => <button className="btn-ghost" onClick={async () => { if (confirm('Delete this document and its metrics?')) { await del(`/documents/${r.id}`); reload() } }}>Delete</button> }]} empty="No documents uploaded" /></div>
    </Page>)
}
