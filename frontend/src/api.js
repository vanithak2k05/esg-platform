const key = () => { try { return localStorage.getItem('esg_api_key') || '' } catch { return '' } }
const h = (extra = {}) => (key() ? { 'X-API-Key': key(), ...extra } : extra)
async function check(r) {
  if (!r.ok) { let m = r.statusText; try { const j = await r.json(); m = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail) } catch {} throw new Error(`${r.status}: ${m}`) }
  return r
}
export const get = async (p) => (await check(await fetch('/api' + p, { headers: h() }))).json()
export const post = async (p, body) => (await check(await fetch('/api' + p, { method: 'POST', headers: h({ 'Content-Type': 'application/json' }), body: JSON.stringify(body || {}) }))).json()
export const del = async (p) => (await check(await fetch('/api' + p, { method: 'DELETE', headers: h() }))).json()
export const upload = async (p, form) => (await check(await fetch('/api' + p, { method: 'POST', headers: h(), body: form }))).json()
export async function download(p, name) {
  const r = await check(await fetch('/api' + p, { headers: h() }))
  const blob = await r.blob(); const a = document.createElement('a')
  a.href = URL.createObjectURL(blob); a.download = name; a.click(); URL.revokeObjectURL(a.href)
}
export const setKey = (k) => { try { localStorage.setItem('esg_api_key', k) } catch {} }
export const getKey = key
