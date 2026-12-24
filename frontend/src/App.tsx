import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BadgeDollarSign, CircleHelp, FolderOpen, Plus, Settings2, Trash2, Upload } from 'lucide-react'
import { useState } from 'react'
import { Link, NavLink, Navigate, Route, Routes, useNavigate } from 'react-router-dom'
import { api, money, NEEDS, type ProjectRow, type Rate, type Settings } from './api'
import Project from './Project'
import { Button, Dialog, Empty, Notice, StatusTag, useToast } from './ui'

const NAV = [{ to: '/projects', name: 'Projects', Icon: FolderOpen }, { to: '/prices', name: 'Price list', Icon: BadgeDollarSign }, { to: '/how', name: 'How it works', Icon: CircleHelp }, { to: '/settings', name: 'Settings', Icon: Settings2 }]

export default function App() {
  return <div className="min-h-screen lg:flex">
    <aside className="sticky top-0 z-20 flex shrink-0 items-center gap-1 overflow-x-auto border-b border-line bg-white px-4 py-2 lg:h-screen lg:w-56 lg:flex-col lg:items-stretch lg:border-b-0 lg:border-r lg:px-3 lg:py-6">
      <Link to="/projects" className="mr-4 flex items-center gap-2.5 px-2 text-2xl font-bold tracking-tight text-ink lg:mb-7" style={{ fontStretch: '125%' }}>
        <svg width="28" height="28" viewBox="0 0 32 32" aria-hidden><rect width="32" height="32" rx="7" /><path d="M8 8h16v4H12v2.5h9v3.6h-9V20h12v4H8z" fill="#fff" /></svg>esti</Link>
      {NAV.map(n => <NavLink key={n.to} to={n.to} className={({ isActive }) => `flex items-center gap-3 whitespace-nowrap rounded-lg px-3 py-2.5 font-medium transition ${isActive ? 'bg-ink text-white' : 'text-body hover:bg-black/5'}`}><n.Icon size={18} />{n.name}</NavLink>)}
    </aside>
    <main className="min-w-0 flex-1 px-4 py-6 md:px-8 lg:py-8"><Routes>
      <Route path="/projects" element={<Projects />} />
      <Route path="/projects/:id/:step?" element={<Project />} />
      <Route path="/prices" element={<Prices />} />
      <Route path="/how" element={<How />} />
      <Route path="/settings" element={<SettingsPage />} />
      <Route path="*" element={<Navigate to="/projects" replace />} />
    </Routes></main>
  </div>
}

function Projects() {
  const nav = useNavigate(), qc = useQueryClient(), toast = useToast()
  const [open, setOpen] = useState(false), [name, setName] = useState(''), [del, setDel] = useState<ProjectRow | null>(null)
  const { data, error } = useQuery({ queryKey: ['projects'], queryFn: () => api<ProjectRow[]>('/projects'), refetchInterval: q => q.state.data?.some(p => p.job?.running) ? 2500 : false })
  const add = useMutation({ mutationFn: () => api<{ id: number }>('/projects', 'POST', { name }), onSuccess: r => nav(`/projects/${r.id}/files`), onError: e => toast(e.message, true) })
  return <div className="mx-auto max-w-6xl">
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4"><div><h1 className="text-[30px]">Projects</h1><p className="mt-1 text-quiet">Each project is one tender package.</p></div><Button kind="main" onClick={() => setOpen(true)}><Plus size={18} />New project</Button></div>
    {error && <Notice tone="bad">{error.message}</Notice>}
    {data?.length === 0 && <Empty title="Start with a tender package" action={<Button kind="main" onClick={() => setOpen(true)}>New project</Button>}>Drop in the whole folder as you received it: drawings, specifications, spreadsheets. You get a bill of quantities where every number shows its source.</Empty>}
    {!!data?.length && <ul className="panel divide-y divide-line overflow-hidden">{data.map(p => <li key={p.id} className="group flex items-center gap-4 pr-4 transition hover:bg-[#fafbfc]">
      <Link to={`/projects/${p.id}`} className="grid min-w-0 flex-1 gap-x-8 gap-y-1 px-6 py-4.5 md:grid-cols-[1fr_auto_9rem] md:items-center">
        <span className="min-w-0"><strong className="line-clamp-2 text-[16px] font-semibold text-ink">{p.name}</strong><span className="text-sm text-quiet">{p.files} files, {p.sheets} drawings</span></span>
        <span className="text-sm md:text-right">{p.job?.running ? <span className="font-semibold text-cobalt">Working now</span> : p.lines ? <>{p.lines} BOQ lines<br /><span className="text-quiet">{p.sheets_read} of {p.sheets} drawings taken off</span></> : <span className="text-quiet">{p.files ? 'Ready for take-off' : 'No files yet'}</span>}</span>
        <span className="font-semibold text-ink md:text-right">{!p.lines ? '' : p.total ? <>{money(p.total)}{!p.complete && <span className="block text-[13px] font-normal text-warn">Not complete</span>}</> : <span className="text-warn">{NEEDS}</span>}</span></Link>
      <button type="button" aria-label={`Delete ${p.name}`} onClick={() => setDel(p)} className="rounded-md p-2 text-quiet opacity-0 transition hover:bg-bad-soft hover:text-bad focus-visible:opacity-100 group-hover:opacity-100"><Trash2 size={17} /></button></li>)}</ul>}
    {open && <Dialog title="New project" onClose={() => setOpen(false)}><form className="space-y-4" onSubmit={e => { e.preventDefault(); add.mutate() }}><label className="block">Project name<input autoFocus required className="field mt-1.5" value={name} onChange={e => setName(e.target.value)} placeholder="Golden Detachment new generator" /></label><Button kind="main" type="submit" disabled={add.isPending}>Create project</Button></form></Dialog>}
    {del && <Dialog title="Delete this project?" onClose={() => setDel(null)}><p className="mb-5">“{del.name}” and its {del.lines} BOQ lines will be removed from Esti. This cannot be undone.</p><div className="flex gap-3"><Button className="bg-bad! border-bad! text-white!" onClick={async () => { try { await api(`/projects/${del.id}`, 'DELETE'); toast('Project deleted') } catch (e: any) { toast(e.message, true) } setDel(null); qc.invalidateQueries({ queryKey: ['projects'] }) }}>Delete project</Button><Button onClick={() => setDel(null)}>Keep it</Button></div></Dialog>}
  </div>
}

function Prices() {
  const [q, setQ] = useState(''), qc = useQueryClient(), toast = useToast()
  const { data } = useQuery({ queryKey: ['rates', q], queryFn: () => api<{ total: number; sources: { source: string; year: number; n: number }[]; rates: Rate[] }>('/rates?q=' + encodeURIComponent(q)), placeholderData: p => p })
  const up = async (f?: File) => { if (!f) return; const b = new FormData(); b.append('file', f); try { const r = await api('/rates/upload', 'POST', b); toast(`${r.added} rates added`); qc.invalidateQueries({ queryKey: ['rates'] }) } catch (e: any) { toast(e.message, true) } }
  return <div className="mx-auto max-w-6xl space-y-5">
    <div className="flex flex-wrap items-end justify-between gap-4"><div><h1 className="text-[30px]">Price list</h1><p className="mt-1 max-w-2xl text-quiet">Unit rates from your own past estimates. Esti prices from this list only, and never asks an AI what something costs.</p></div>
      <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg bg-ink px-4 py-2.5 font-semibold text-white transition focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-cobalt hover:bg-cobalt"><Upload size={17} />Add a past estimate<input type="file" accept=".xlsx,.xlsm" className="sr-only" onChange={e => { up(e.target.files?.[0]); e.target.value = '' }} /></label></div>
    {data?.sources.map(s => <div key={s.source} className="flex flex-wrap justify-between gap-3 border-b border-line pb-3"><span className="text-ink">{s.source}</span><span className="text-quiet">{s.n} rates from {s.year ?? 'an unknown year'}</span></div>)}
    <input aria-label="Search rates" className="field max-w-md" placeholder="Search, for example gypsum board" value={q} onChange={e => setQ(e.target.value)} />
    <div className="panel overflow-x-auto"><table className="w-full min-w-[640px]"><thead className="border-b border-line text-left text-sm text-quiet"><tr><th className="px-5 py-3 font-medium">Item</th><th className="px-3 font-medium">Unit</th><th className="px-3 text-right font-medium">Labour</th><th className="px-3 text-right font-medium">Material</th><th className="px-3 text-right font-medium">Together</th><th className="px-5 text-right font-medium">Year</th></tr></thead>
      <tbody className="divide-y divide-line">{data?.rates.map(r => <tr key={r.id}><td className="px-5 py-2.5 text-ink">{r.description}</td><td className="px-3">{r.unit}</td><td className="px-3 text-right">{r.labour.toFixed(2)}</td><td className="px-3 text-right">{r.material.toFixed(2)}</td><td className="px-3 text-right font-semibold text-ink">{(r.labour + r.material).toFixed(2)}</td><td className="px-5 text-right">{r.year}</td></tr>)}</tbody></table>
      {data?.rates.length === 0 && <p className="px-5 py-8 text-quiet">{data.total ? 'Nothing matches that search.' : 'Add a priced Excel estimate to build your list.'}</p>}</div>
  </div>
}

const STEPS: [string, string, string][] = [
  ['Files', 'Drop in the package as it came, or paste a Google Drive link.', 'Unpacks it and sorts drawings, specifications, amendments and quantity tables.'],
  ['Reading', 'Look over the drawing list and any warnings.', 'Reads all printed text, finds sheet numbers, titles and scales, and reads scanned sheets.'],
  ['Brief', 'Say what you want priced.', 'Pulls out closing dates, bonds and mandatory requirements, each with its source.'],
  ['Take-off', 'Choose the drawings, then check the results against them.', 'Lists the work on each drawing and shows where each number is printed.'],
  ['Queries', 'Answer what you know. Send the rest to the client.', 'Asks a question wherever the documents leave a gap, instead of guessing.'],
  ['Quantities', 'Correct and approve lines.', 'Works out every quantity with checked units: length times height has to give an area.'],
  ['Estimate', 'Confirm the rates.', 'Suggests rates from your own past estimates and says how close the match is.'],
  ['Subcontracts', 'Enter the quotes you received.', 'Swaps your own cost for the subcontract price in that trade.'],
  ['Quote', 'Download and send.', 'Builds the Excel estimate with live formulas, and a Word quotation.'],
]
function How() {
  return <div className="mx-auto max-w-5xl"><h1 className="text-[30px]">How it works</h1><p className="mb-8 mt-1 max-w-2xl text-quiet">From the tender package to a finished quote in nine steps. You stay in charge of every number.</p>
    <ol className="panel divide-y divide-line">{STEPS.map(([n, you, tool], i) => <li key={n} className="grid gap-x-8 gap-y-2 px-6 py-5 md:grid-cols-[11rem_1fr_1fr]"><h3 className="flex items-baseline gap-3 text-[17px]"><span className="w-4 text-cobalt">{i + 1}</span>{n}</h3><p><strong className="block text-sm text-ink">You</strong>{you}</p><p><strong className="block text-sm text-ink">Esti</strong>{tool}</p></li>)}</ol>
    <h2 className="mb-4 mt-10 text-xl">What the labels mean</h2>
    <dl className="grid gap-x-8 gap-y-6 md:grid-cols-3">{([['confirmed', 'Every number is printed in a note or schedule that Esti quoted, and the units work out. Or you entered it yourself.'], ['estimate', 'The numbers are really on the drawing, but someone has to check that the right dimension was used or that each label is one item.'], ['scope', 'The work is required, but its quantity is not proven. It stays empty and becomes a question for you.']] as const).map(([s, t]) => <div key={s}><dt className="mb-2"><StatusTag status={s} /></dt><dd>{t}</dd></div>)}</dl>
    <div className="mt-10"><Notice tone="info">Esti prevents made-up numbers. It cannot promise that it noticed every item on a drawing, so an estimator should still look over each sheet before you bid.</Notice></div></div>
}

function SettingsPage() {
  const qc = useQueryClient(), toast = useToast()
  const { data } = useQuery({ queryKey: ['settings'], queryFn: () => api<Settings>('/settings') })
  const [v, setV] = useState<Partial<Settings>>({}), [test, setTest] = useState<{ ok: boolean; message: string } | null>(null), [busy, setBusy] = useState(false)
  if (!data) return null
  const f = (k: keyof Settings) => ({ value: (v[k] ?? data[k]) as string, onChange: (e: any) => setV({ ...v, [k]: e.target.value }), className: 'field mt-1.5' })
  const save = async () => { setBusy(true); setTest(null); try { await api('/settings', 'PUT', v); setV({}); await qc.invalidateQueries({ queryKey: ['settings'] }); setTest(await api('/settings/test', 'POST')) } catch (e: any) { toast(e.message, true) } setBusy(false) }
  return <form className="mx-auto max-w-3xl space-y-6" onSubmit={e => { e.preventDefault(); save() }}>
    <div><h1 className="text-[30px]">Settings</h1><p className="mt-1 text-quiet">Drawings are read by the AI model on this computer.</p></div>
    <section className="panel space-y-4 p-6"><h2 className="text-lg">On this computer</h2><p>Runs through Ollama. Private and unlimited: nothing leaves this computer.</p>
      <div className="grid gap-4 sm:grid-cols-2"><label className="block">Model<input {...f('ollama_model')} /></label><label className="block">Address<input {...f('ollama_url')} /></label></div></section>
    <section className="panel space-y-4 p-6"><h2 className="text-lg">OpenRouter</h2><p>Optional, and off unless you choose it below. Drawings are then sent to an online service. Create a key at <a className="font-semibold text-cobalt underline" href="https://openrouter.ai/keys" target="_blank" rel="noreferrer">OpenRouter</a>. Free models there may keep what you send, so do not use it for confidential tenders.</p>
      <label className="block">API key<input autoComplete="off" spellCheck={false} placeholder="Paste your key" {...f('openrouter_key')} /></label><label className="block">Models, best first<input {...f('openrouter_models')} /></label></section>
    <section className="panel space-y-4 p-6"><label className="block">Which AI to use<select {...f('provider_order')}><option value="ollama">This computer only (nothing leaves it)</option><option value="openrouter, ollama">OpenRouter first, then this computer</option></select></label></section>
    <div className="flex flex-wrap items-center gap-4 pb-8"><Button kind="main" type="submit" disabled={busy}>{busy ? 'Testing' : 'Save and test'}</Button>{test && <span role="status" className={`font-medium ${test.ok ? 'text-ok' : 'text-bad'}`}>{test.message}</span>}</div>
  </form>
}
