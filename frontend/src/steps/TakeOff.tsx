import { useQuery } from '@tanstack/react-query'
import { Check, Loader2, Sparkles, Trash2 } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, calm, NEEDS, num, sheetName, type Box, type Evidence, type Item, type Query, type Sheet } from '../api'
import type { StepProps } from '../Project'
import { Button, Edit, Empty, Notice, StatusTag } from '../ui'
import { Viewer } from '../Viewer'
import { Next } from './Intake'
import { Along } from './Money'

/** "count × length" with the names swapped for the real values, so anyone can follow the maths. */
export function Working({ i }: { i: Item }) {
  if (!i.formula || !i.inputs.length) return null
  if (i.formula === 'stated_quantity') return <p className="text-[13.5px]">The drawing states this quantity outright.</p>
  const by = Object.fromEntries(i.inputs.map(x => [x.name, x]))
  const parts = i.formula.split(/([A-Za-z_]\w*)/).map((t, k) => by[t] ? <span key={k} title={t.replace(/_/g, ' ')} className="font-semibold text-ink">{num(by[t].value)}{by[t].unit === 'ea' ? '' : ' ' + by[t].unit}</span> : t === 'ceil' ? 'round up' : t.replace(/\*/g, ' × ').replace(/\//g, ' ÷ '))
  return <p className="text-[13.5px]">{parts}{i.qty !== null && <> = <span className="font-semibold text-ink">{num(i.qty)} {i.unit}</span></>}</p>
}

export function TakeOff({ p, items, aside, settings, act, refresh }: StepProps) {
  const [params, setParams] = useSearchParams()
  const [picked, setPicked] = useState<Set<number>>(new Set()), [ev, setEv] = useState<{ e: Evidence; n: number } | null>(null), [openId, setOpen] = useState<number | null>(null)
  const live = useMemo(() => p.sheets.filter(s => s.standing === 'current'), [p.sheets])
  const cur = p.sheets.find(s => s.id === Number(params.get('sheet'))) ?? live.find(s => s.state === 'done') ?? live[0]
  const groups = useMemo(() => { const g: Record<string, Sheet[]> = {}; for (const s of live) (g[s.discipline] ??= []).push(s); return g }, [live])
  const count = useMemo(() => { const c: Record<number, number> = {}; for (const i of items) if (i.page_id) c[i.page_id] = (c[i.page_id] ?? 0) + 1; return c }, [items])
  const adding = [...items, ...aside].find(i => i.id === Number(params.get('add')) && i.unit === 'M'), [chosen, setChosen] = useState<Set<number>>(new Set())
  const { data: lengths } = useQuery({ queryKey: ['lengths', cur?.id], queryFn: () => api<{ text: string; metres: number; box: Box }[]>(`/pages/${cur!.id}/lengths`), enabled: !!adding && !!cur, staleTime: Infinity, retry: false })
  const addUp = (id: number | null) => { setChosen(new Set()); setEv(null); setParams(id ? { sheet: String(cur!.id), add: String(id) } : { sheet: String(cur!.id) }, { replace: true }) }
  const sum = lengths ? [...chosen].reduce((a, n) => a + (lengths[n]?.metres ?? 0), 0) : 0
  if (!cur) return <Empty title="No drawings yet"><Link className="font-semibold text-cobalt underline" to={`/projects/${p.id}/files`}>Add drawings</Link> to start the take-off.</Empty>
  const go = (id: number) => { setEv(null); setChosen(new Set()); setOpen(null); setParams({ sheet: String(id) }, { replace: true }) }
  const toggle = (ids: number[]) => setPicked(s => { const n = new Set(s), all = ids.every(i => n.has(i)); ids.forEach(i => all ? n.delete(i) : n.add(i)); return n })
  const show = (e: Evidence) => { if (e.page_id !== cur.id) setParams({ sheet: String(e.page_id) }, { replace: true }); setEv({ e, n: (ev?.n ?? 0) + 1 }) }
  const mine = items.filter(i => i.page_id === cur.id || (openId === i.id && ev))
  const run = (ids: number[]) => act(`/projects/${p.id}/takeoff`, 'POST', { pages: ids }).then(r => r && setPicked(new Set()))
  const ready = settings.active.length > 0
  return <div className="space-y-5">
    {!ready && <Notice action={<Link to="/settings" className="font-semibold underline">Open settings</Link>}>No AI model is set up yet, so drawings cannot be read automatically. You can still measure and count by hand.</Notice>}
    {cur.standing !== 'current' && <Notice>This copy of {sheetName(cur)} is not in use. {cur.standing === 'superseded' ? 'A later revision replaced it.' : 'It is an extra copy.'}{cur.replaced_by && <> <button type="button" className="font-semibold underline" onClick={() => go(cur.replaced_by!)}>Open the one in use</button></>}</Notice>}
    {adding && <div className="panel flex flex-wrap items-center gap-x-5 gap-y-3 px-5 py-3.5" role="status"><div className="min-w-0 flex-1"><p className="font-medium text-ink">Click every printed length that belongs to “{adding.description}”</p><p className="text-[14px]">{!lengths ? `Finding the printed lengths.${cur.src === 'ocr' ? ' This is a scan, so the first time takes one to two minutes.' : ''}` : !lengths.length ? 'No printed lengths were found on this drawing. Measure it with the Length tool instead.' : chosen.size ? <>{[...chosen].map(n => num(lengths[n].metres)).join(' + ')} = <strong className="text-ink">{num(Math.round(sum * 1000) / 1000)} m</strong></> : `${lengths.length} lengths found, outlined in blue. Zoom in to tell them apart.`}</p></div>
      <Button kind="main" disabled={!chosen.size} onClick={async () => { const r = await act(`/items/${adding.id}/lengths`, 'POST', { page: cur.id, picks: [...chosen] }, 'Length added up'); if (r) { addUp(null); setOpen(adding.id) } }}>Use this length</Button><Button kind="quiet" onClick={() => addUp(null)}>Cancel</Button></div>}
    <div className="grid items-start gap-4 xl:grid-cols-[230px_minmax(0,1fr)_370px]">
      <section aria-label="Drawings" className="panel flex max-h-80 flex-col xl:h-[78vh] xl:max-h-none"><div className="min-h-0 flex-1 overflow-y-auto p-2">{Object.entries(groups).map(([g, ss]) => <div key={g} className="mb-2">
        <label className="flex cursor-pointer items-center gap-2.5 px-2 py-1.5 font-semibold text-ink"><input type="checkbox" className="size-4 accent-[#2342e0]" checked={ss.every(s => picked.has(s.id))} onChange={() => toggle(ss.map(s => s.id))} />{g}</label>
        {ss.map(s => <div key={s.id} className={`flex items-start gap-2.5 rounded-lg px-2 py-1.5 ${s.id === cur.id ? 'bg-cobalt-soft' : 'hover:bg-black/4'}`}><input type="checkbox" aria-label={`Select ${sheetName(s)}`} className="mt-1 size-4 shrink-0 accent-[#2342e0]" checked={picked.has(s.id)} onChange={() => toggle([s.id])} />
          <button type="button" onClick={() => go(s.id)} aria-current={s.id === cur.id} className="min-w-0 flex-1 text-left"><span className="flex items-center justify-between gap-1 font-semibold text-ink">{sheetName(s)}{s.state === 'reading' ? <Loader2 size={15} className="animate-spin text-cobalt" aria-label="Reading now" /> : s.state === 'queued' ? <span className="text-xs font-medium text-quiet">Waiting</span> : s.state === 'failed' ? <span className="text-xs text-bad">Failed</span> : s.state === 'done' ? <span className="flex items-center gap-1 text-xs text-ok"><Check size={13} strokeWidth={3} />{count[s.id] ?? 0}</span> : count[s.id] ? <span className="text-xs text-quiet">{count[s.id]}</span> : null}</span>
            <span className="line-clamp-2 text-[12.5px] leading-snug text-quiet">{calm(s.title)}</span></button></div>)}</div>)}</div>
        <div className="border-t border-line p-3"><Button kind="main" className="w-full" disabled={!ready || !picked.size || p.job?.running} onClick={() => run([...picked])}><Sparkles size={17} />{picked.size ? `Take off ${picked.size} ${picked.size === 1 ? 'drawing' : 'drawings'}` : 'Select drawings'}</Button></div></section>
      <Viewer sheet={cur} marks={ev && ev.e.page_id === cur.id ? ev.e.boxes : []} focus={ev?.n ?? 0} shapes={items.filter(i => i.page_id === cur.id && i.shape)} divisions={settings.divisions} onAdded={refresh} choices={adding ? lengths?.map(l => l.box) : undefined} chosen={chosen} onChoose={n => setChosen(s => { const c = new Set(s); if (!c.delete(n)) c.add(n); return c })} height="h-[70vh] xl:h-[78vh]" />
      <section aria-label="Work on this drawing" className="panel flex flex-col xl:h-[78vh]"><header className="border-b border-line px-4 py-3"><h2 className="text-[17px]">{sheetName(cur)}</h2><p className="text-[13px] text-quiet">{cur.read_by ? `${mine.length} lines, read by ${cur.read_by.split('/').slice(1).join('/')}` : `${mine.length} lines`}</p></header>
        <div className="min-h-0 flex-1 overflow-y-auto">
          {cur.error && <div className="p-3"><Notice tone="bad">{cur.error}</Notice></div>}
          {!mine.length && <div className="p-5 text-quiet">{cur.state === 'reading' ? 'Reading this drawing now.' : cur.state === 'done' ? 'No work was found on this drawing. Look it over, and measure anything that was missed.' : <><p className="mb-4">This drawing has not been taken off yet.</p><Button disabled={!ready || p.job?.running || cur.standing !== 'current'} onClick={() => run([cur.id])}><Sparkles size={16} />Take off this drawing</Button></>}</div>}
          <ul className="divide-y divide-line">{mine.map(i => { const open = openId === i.id; return <li key={i.id} className={open ? 'bg-[#fafbff]' : ''}>
            <button type="button" aria-expanded={open} onClick={() => { setOpen(open ? null : i.id); if (!open && i.evidence[0]) show(i.evidence[0]) }} className="w-full px-4 py-3 text-left hover:bg-black/2"><span className="flex items-start justify-between gap-3"><span className="text-ink">{i.description}</span><strong className="whitespace-nowrap text-ink">{i.qty === null ? <span className="font-medium text-warn">{NEEDS}</span> : <>{num(i.qty)} {i.unit}</>}</strong></span><span className="mt-1.5 flex items-center gap-2"><StatusTag status={i.status} />{!!i.reviewed && <span className="text-[12.5px] font-semibold text-ok">Checked</span>}</span></button>
            {open && <div className="space-y-3 px-4 pb-4"><Working i={i} />{i.reasons.map((r, k) => <p key={k} className="text-[13.5px]">{r}.</p>)}{i.note && <p className="text-[13.5px] text-quiet">{i.note}</p>}
              {i.repeat_of && <p className="text-[13.5px] text-warn">A very similar line is on another drawing. Make sure it is not counted twice.</p>}
              {i.evidence.length > 0 && <div><p className="mb-1.5 text-[13px] text-quiet">Show it on the drawing</p><div className="flex flex-wrap gap-1.5">{i.evidence.map((e, k) => <button key={k} type="button" onClick={() => show(e)} title={`${e.for}, ${e.sheet}`} className={`max-w-full truncate rounded px-2 py-1 text-[13px] text-ink transition ${ev?.e === e ? 'bg-marker' : 'bg-marker/35 hover:bg-marker'}`}>{e.quote}{e.boxes.length > 1 && e.for !== 'item' ? ` × ${e.boxes.length}` : ''}</button>)}</div></div>}
              <Along i={i} act={act} />
              {i.unit === 'M' && i.qty === null && i.page_id === cur.id && <Button small onClick={() => addUp(i.id)}>Add up printed lengths</Button>}
              <div className="flex items-center gap-2"><Edit label="Quantity" number className="w-28! border-[#cdd2dc]! bg-white!" placeholder="Quantity" value={i.qty} onSave={v => act(`/items/${i.id}`, 'PATCH', { qty: v })} /><span className="text-sm">{i.unit}</span>{!i.reviewed && i.qty !== null && <Button small kind="main" onClick={() => act(`/items/${i.id}`, 'PATCH', { reviewed: true })}>It’s right</Button>}<Button small kind="quiet" className="ml-auto" aria-label="Remove line" onClick={() => act(`/items/${i.id}`, 'DELETE', undefined, 'Line removed')}><Trash2 size={15} /></Button></div></div>}</li> })}</ul>
          {aside.some(i => i.page_id === cur.id) && <p className="border-t border-line px-4 py-3 text-[13.5px]"><Link className="font-semibold text-cobalt hover:underline" to={`/projects/${p.id}/quantities`}>{aside.filter(i => i.page_id === cur.id).length} lines set aside</Link> because they are not separate work.</p>}
          {cur.rejected.length > 0 && <details className="border-t border-line px-4 py-3 text-[13.5px]"><summary className="font-semibold text-ink">{cur.rejected.length} AI suggestions thrown out</summary><p className="my-2 text-quiet">The drawing does not contain the words the AI quoted, so these were not added.</p><ul className="space-y-2">{cur.rejected.map((r, k) => <li key={k}><span className="text-ink">{r.description}</span><br />{r.why}</li>)}</ul></details>}
          {cur.state === 'done' && <div className="border-t border-line p-3"><Button small kind="quiet" disabled={!ready || p.job?.running} onClick={() => run([cur.id])}>Read this drawing again</Button></div>}
        </div></section></div>
    {items.length > 0 && <Next p={p} to="queries">Continue to the queries</Next>}
  </div>
}

export function Queries({ p, act }: StepProps) {
  const { data } = useQuery({ queryKey: ['queries', String(p.id)], queryFn: () => api<Query[]>(`/projects/${p.id}/queries`) })
  if (!data) return null
  const open = data.filter(q => !q.done), done = data.filter(q => q.done)
  if (!data.length) return <Empty title="No queries">When a drawing leaves a gap, the question shows up here.</Empty>
  return <div className="space-y-5"><p className="max-w-3xl">{open.length ? `${open.length} questions the documents do not settle. Fill in what you know. Anything left open is listed in the Excel export, ready to send to the client.` : 'Every question has been dealt with.'}</p>
    {open.length > 0 && <ul className="panel divide-y divide-line">{open.map(q => <QueryRow key={q.id} q={q} p={p} act={act} />)}</ul>}
    {done.length > 0 && <details className="panel px-5 py-4"><summary className="font-semibold text-ink">{done.length} settled</summary><ul className="mt-3 space-y-3">{done.map(q => <li key={q.id}><span className="text-ink">{q.question}</span><br />{q.answer || 'Set aside'}</li>)}</ul></details>}
    <Next p={p} to="quantities">Continue to the quantities</Next></div>
}
function QueryRow({ q, p, act }: { q: Query } & Pick<StepProps, 'p' | 'act'>) {
  const [a, setA] = useState(''), [n, setN] = useState('')
  const measured = q.item_id !== null, qty = Number(n.replace(/,/g, ''))
  return <li className="grid gap-x-8 gap-y-3 px-5 py-4 lg:grid-cols-[1fr_26rem]"><div><p className="font-medium text-ink">{q.question}</p>{q.why && <p className="mt-0.5 text-[14px] text-quiet">{q.why}</p>}{q.page_id && <Link className="text-[13.5px] font-medium text-cobalt hover:underline" to={`/projects/${p.id}/takeoff?sheet=${q.page_id}`}>Look at {q.sheet || 'the drawing'}</Link>}</div>
    <form className="flex items-start gap-2" onSubmit={e => { e.preventDefault(); act(`/queries/${q.id}`, 'POST', { answer: a, qty: measured && qty > 0 ? qty : null }) }}>
      {measured ? <><input aria-label={`Quantity in ${q.unit}`} inputMode="decimal" className="field w-28!" placeholder={q.unit ?? ''} value={n} onChange={e => setN(e.target.value)} /><input aria-label="Where it comes from" className="field" placeholder="Where it comes from" value={a} onChange={e => setA(e.target.value)} /></> : <input aria-label="Answer" className="field" placeholder="Answer" value={a} onChange={e => setA(e.target.value)} />}
      <Button type="submit" className="py-2!" disabled={measured ? !(qty > 0) : !a.trim()}>Save</Button><Button kind="quiet" className="px-2! py-2!" onClick={() => act(`/queries/${q.id}`, 'POST', { answer: '' })}>Set aside</Button></form></li>
}
