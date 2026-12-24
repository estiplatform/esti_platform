import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Check } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { Link, Navigate, useParams } from 'react-router-dom'
import { api, type Item, type Project as P, type Settings } from './api'
import { Brief, Files, Reading } from './steps/Intake'
import { Estimate, Quantities, Quote, Subcontracts } from './steps/Money'
import { Queries, TakeOff } from './steps/TakeOff'
import { Notice, Progress, useToast } from './ui'

export type StepProps = { p: P; items: Item[]; aside: Item[]; settings: Settings; refresh: () => void; act: (path: string, method?: string, body?: unknown, done?: string) => Promise<any> }
const STEPS = [
  { id: 'files', name: 'Files', C: Files, ok: (p: P) => p.files.length > 0 },
  { id: 'reading', name: 'Reading', C: Reading, ok: (p: P) => p.files.length > 0 && p.files.every(f => f.kind !== 'new') },
  { id: 'brief', name: 'Brief', C: Brief, ok: (p: P) => p.facts.length > 0 || !!p.brief },
  { id: 'takeoff', name: 'Take-off', C: TakeOff, ok: (p: P) => p.sheets.some(s => s.state === 'done') },
  { id: 'queries', name: 'Queries', C: Queries, ok: (p: P) => p.totals.lines > 0 && p.open_queries === 0 },
  { id: 'quantities', name: 'Quantities', C: Quantities, ok: (p: P) => p.totals.lines > 0 && p.totals.unchecked === 0 },
  { id: 'estimate', name: 'Estimate', C: Estimate, ok: (p: P) => p.totals.lines > 0 && !p.totals.unpriced && !p.totals.open },
  { id: 'subcontracts', name: 'Subcontracts', C: Subcontracts, ok: (p: P) => p.totals.divisions.some(d => d.sub !== null) },
  { id: 'quote', name: 'Quote', C: Quote, ok: () => false },
]

export default function Project() {
  const { id, step } = useParams(), qc = useQueryClient(), toast = useToast(), nav = useRef<HTMLElement>(null)
  const { data: p, error } = useQuery({ queryKey: ['project', id], queryFn: () => api<P>(`/projects/${id}`), refetchInterval: q => (q.state.data?.job?.running ? 1800 : false) })
  const { data: items } = useQuery({ queryKey: ['items', id], queryFn: () => api<Item[]>(`/projects/${id}/items`), refetchInterval: p?.job?.running && p.job.kind === 'takeoff' ? 3000 : false })
  const { data: settings } = useQuery({ queryKey: ['settings'], queryFn: () => api<Settings>('/settings') })
  const refresh = () => { for (const k of ['project', 'items', 'queries', 'subs']) qc.invalidateQueries({ queryKey: [k, id] }) }
  const was = useRef(false)
  useEffect(() => { if (was.current && !p?.job?.running) refresh(); was.current = !!p?.job?.running }, [p?.job?.running]) // eslint-disable-line
  useEffect(() => { nav.current?.querySelector('[aria-current]')?.scrollIntoView({ block: 'nearest', inline: 'center' }) }, [step, !!p]) // eslint-disable-line
  const act: StepProps['act'] = async (path, method = 'POST', body, done) => {
    try { const r = await api(path, method, body); if (done) toast(done); refresh(); return r ?? true } catch (e: any) { toast(e.message, true); return null }
  }
  if (error) return <div className="mx-auto max-w-3xl"><Notice tone="bad">{error.message}</Notice></div>
  if (!p || !items || !settings) return null
  if (!step) return <Navigate replace to={`/projects/${id}/${!p.files.length ? 'files' : p.totals.lines ? 'takeoff' : 'reading'}`} />
  const live = items.filter(i => !i.replaced), aside = items.filter(i => i.aside && i.aside !== 'keep')
  const S = STEPS.find(s => s.id === step)
  if (!S) return <Navigate replace to={`/projects/${id}`} />
  return <div className="mx-auto max-w-[1500px] space-y-5">
    <h1 className="text-2xl">{p.name}</h1>
    <nav ref={nav} aria-label="Steps" className="panel overflow-x-auto p-1.5"><ol className="flex min-w-[860px]">{STEPS.map((s, i) => {
      const on = s.id === step, ok = s.ok(p)
      return <li key={s.id} className="flex-1"><Link to={`/projects/${id}/${s.id}`} aria-current={on ? 'step' : undefined} className={`flex flex-col items-center gap-1 rounded-[10px] px-2 py-2.5 text-[13.5px] font-medium transition ${on ? 'bg-cobalt-soft text-cobalt' : 'hover:bg-black/4'}`}>
        <span className={`grid size-7 place-items-center rounded-full text-[13px] font-bold ${on ? 'bg-cobalt text-white' : ok ? 'bg-ink text-white' : 'bg-ground text-quiet'}`}>{ok && !on ? <Check size={15} strokeWidth={3} aria-label="done" /> : i + 1}</span>{s.name}</Link></li>
    })}</ol></nav>
    <Progress job={p.job} onStop={() => act(`/projects/${id}/stop`)} />
    {p.job?.error && !p.job.running && <Notice tone="bad" action={/key|model/i.test(p.job.error) && <Link to="/settings" className="font-semibold underline">Open settings</Link>}>The last run stopped. {p.job.error}</Notice>}
    <S.C p={p} items={live} aside={aside} settings={settings} refresh={refresh} act={act} />
  </div>
}
