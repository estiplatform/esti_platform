export type Status = 'confirmed' | 'estimate' | 'scope'
export type Box = [number, number, number, number]
export type Evidence = { page_id: number; sheet: string; quote: string; boxes: Box[]; for: string }
export type Item = {
  id: number; page_id: number | null; division: string; description: string; unit: string; qty: number | null; formula: string
  inputs: { name: string; kind: string; value: number; unit: string; sheet: string }[]; evidence: Evidence[]; status: Status; reasons: string[]
  source: string; note: string; ref: string; waste: number; labour: number | null; material: number | null; rate_src: string
  reviewed: number; repeat_of: number | null; shape: '' | { kind: string; points: [number, number][] }; replaced: number
  aside: string; spacing: [number, string] | null
}
export type Sheet = {
  id: number; file_id: number; idx: number; sheet: string; title: string; discipline: string; scales: number[]; src: string; w: number; h: number
  state: '' | 'queued' | 'reading' | 'done' | 'failed'; read_by: string; error: string; rejected: { description: string; why: string }[]
  standing: 'current' | 'superseded' | 'duplicate'; replaced_by: number | null; revision: string
}
export type PFile = { id: number; name: string; kind: string; pages: number; note: string }
export type Job = { kind: string; running: boolean; done: number; total: number; message: string; error: string } | null
export type Fact = { id: number; label: string; value: string; quote: string; page_id: number; boxes: Box[]; idx: number; file: string }
export type Division = { division: string; name: string; lines: number; labour: number; material: number; own: number; sub: number | null; sub_name?: string; cost: number; missing: number }
export type Totals = { divisions: Division[]; subtotal: number; insurance: number; markup: number; total: number; unpriced: number; open: number; unchecked: number; lines: number }
export type Project = {
  id: number; name: string; brief: string; insurance: number; markup: number; escalation: number; files: PFile[]; sheets: Sheet[]; facts: Fact[]
  job: Job; sections: { code: string; page_id: number }[]; totals: Totals; open_queries: number
}
export type ProjectRow = { id: number; name: string; files: number; sheets: number; sheets_read: number; lines: number; total: number; complete: boolean; job: Job }
export type Query = { id: number; item_id: number | null; page_id: number | null; question: string; why: string; answer: string; done: number; sheet: string; title: string; unit: string | null }
export type Rate = { id: number; description: string; unit: string; labour: number; material: number; year: number | null; source: string; score?: number; size_differs?: boolean }
export type Settings = Record<'openrouter_key' | 'openrouter_models' | 'ollama_url' | 'ollama_model' | 'provider_order', string> & {
  active: string[]; divisions: Record<string, string>; units: string[]
}

export async function api<T = any>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const form = body instanceof FormData
  let r: Response
  try {
    r = await fetch('/api' + path, { method, body: form ? body : body === undefined ? undefined : JSON.stringify(body), headers: form || body === undefined ? {} : { 'Content-Type': 'application/json' } })
  } catch {
    throw new Error('The app is not responding. Check that it is still running.')
  }
  if (!r.ok) {
    const d = (await r.json().catch(() => null))?.detail
    throw new Error(typeof d === 'string' ? d : Array.isArray(d) ? 'Check the values you entered: ' + d.map((x: any) => x.msg).join(', ') : 'Something went wrong (' + r.status + ')')
  }
  return r.json()
}
export const NEEDS = 'Needs input'
export const money = (n: number) => n.toLocaleString('en-CA', { style: 'currency', currency: 'CAD' })
export const num = (n: number | null) => (n === null ? '' : n.toLocaleString('en-CA', { maximumFractionDigits: 3 }))
export const sheetName = (s: { sheet: string; idx: number }) => s.sheet || 'Page ' + (s.idx + 1)
export const calm = (t: string) => t === t.toUpperCase() ? t.toLowerCase().replace(/^./, c => c.toUpperCase()) : t
