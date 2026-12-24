import { ArrowRight, FolderUp, UploadCloud } from 'lucide-react'
import { useRef, useState, type DragEvent } from 'react'
import { Link } from 'react-router-dom'
import { api, calm, sheetName, type Fact, type Sheet } from '../api'
import type { StepProps } from '../Project'
import { Button, Dialog, Empty, Notice, useToast } from '../ui'
import { Viewer } from '../Viewer'

const KIND: Record<string, string> = { drawings: 'Drawings', specification: 'Specification', invitation: 'Invitation', amendment: 'Amendment', quantities: 'Quantities', 'past estimate': 'Past estimate', other: 'Other', unread: 'Not read', new: 'Waiting' }
export const Next = ({ p, to, children }: { p: { id: number }; to: string; children: string }) =>
  <div className="flex justify-end"><Link to={`/projects/${p.id}/${to}`} className="inline-flex items-center gap-2 rounded-lg bg-ink px-4 py-2.5 font-semibold text-white shadow-[0_8px_18px_-8px_rgb(0_0_0/.5)] transition hover:bg-cobalt">{children}<ArrowRight size={17} aria-hidden /></Link></div>

async function collect(e: DragEvent): Promise<{ file: File; name: string }[]> {
  const out: { file: File; name: string }[] = []
  const walk = async (en: any, pre: string): Promise<void> => {
    if (en.isFile) out.push({ file: await new Promise((a, b) => en.file(a, b)), name: pre + en.name })
    else { const r = en.createReader(); for (;;) { const b: any[] = await new Promise((x, y) => r.readEntries(x, y)); if (!b.length) break; for (const x of b) await walk(x, pre + en.name + '/') } }
  }
  await Promise.all([...e.dataTransfer.items].map(i => i.webkitGetAsEntry()).filter(Boolean).map(x => walk(x, '')))
  return out
}

export function Files({ p, items, act, refresh }: StepProps) {
  const [over, setOver] = useState(false), [sent, setSent] = useState<string>(''), [link, setLink] = useState('')
  const [drive, setDrive] = useState<{ id: string; entries: { id: string; name: string; folder: boolean }[] } | null>(null)
  const f1 = useRef<HTMLInputElement>(null), f2 = useRef<HTMLInputElement>(null), toast = useToast()
  const busy = !!sent || !!p.job?.running
  const send = async (list: { file: File; name: string }[]) => {
    list = list.filter(x => !/(^|\/)(\.|~\$|desktop\.ini|thumbs\.db)/i.test(x.name))
    if (!list.length) return
    try {
      for (let i = 0; i < list.length; i++) { setSent(`Adding ${i + 1} of ${list.length}: ${list[i].name}`); const b = new FormData(); b.append('files', list[i].file, list[i].name); await api(`/projects/${p.id}/files`, 'POST', b) }
      await act(`/projects/${p.id}/read`)
    } catch (e: any) { toast(e.message, true) }
    setSent(''); refresh()
  }
  const pick = (l: FileList | null) => l && send([...l].map(f => ({ file: f, name: f.webkitRelativePath || f.name })))
  const find = async () => { try { const d = await api('/drive/list', 'POST', { url: link }); if (!d.entries.length) throw new Error('That folder is empty or private. Set its sharing to “Anyone with the link”.'); if (d.entries.some((x: any) => x.folder)) setDrive(d); else pull(d.id) } catch (e: any) { toast(e.message, true) } }
  const pull = async (id: string) => { setDrive(null); setLink(''); await act(`/projects/${p.id}/drive`, 'POST', { folder_id: id }) }
  const waiting = p.files.filter(f => f.kind === 'new').length
  return <div className="space-y-5">
    <div onDragOver={e => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)} onDrop={async e => { e.preventDefault(); setOver(false); if (!busy) send(await collect(e)) }}
      className={`panel p-3 transition ${over ? 'shadow-lift' : ''}`}><div className={`flex flex-col items-center gap-3 rounded-[10px] border-2 border-dashed px-6 py-10 text-center transition ${over ? 'border-cobalt bg-cobalt-soft' : 'border-[#cdd2dc]'}`}>
        <UploadCloud size={30} className="text-ink" aria-hidden /><h2 className="text-xl">Drop in the tender as it came</h2><p className="text-quiet">A folder, a zip, or loose files. PDF, Excel, Word and images. Nothing needs sorting first.</p>
        {sent ? <p role="status" className="font-medium text-cobalt">{sent}</p> : <div className="flex flex-wrap justify-center gap-3 pt-1"><Button kind="main" disabled={busy} onClick={() => f1.current?.click()}><FolderUp size={18} />Choose a folder</Button><Button disabled={busy} onClick={() => f2.current?.click()}>Choose files</Button></div>}
        <input ref={f1} type="file" hidden multiple {...({ webkitdirectory: '' } as object)} onChange={e => { pick(e.target.files); e.target.value = '' }} /><input ref={f2} type="file" hidden multiple onChange={e => { pick(e.target.files); e.target.value = '' }} />
      </div>
      <form onSubmit={e => { e.preventDefault(); find() }} className="flex flex-wrap items-center gap-3 px-3 pb-2 pt-4"><label htmlFor="drive" className="text-ink">Or from Google Drive</label><input id="drive" required value={link} onChange={e => setLink(e.target.value)} className="field min-w-60 flex-1" placeholder="Paste a folder link that anyone can view" /><Button type="submit" disabled={busy}>Get files</Button></form></div>
    {waiting > 0 && !busy && <Notice tone="info" action={<Button small kind="main" onClick={() => act(`/projects/${p.id}/read`)}>Read the files</Button>}>{waiting} files are waiting to be read.</Notice>}
    {p.files.length > 0 && <ul className="panel divide-y divide-line">{p.files.map(f => <li key={f.id} className="flex flex-wrap items-center gap-x-5 gap-y-1 px-5 py-3">
      <span className="min-w-0 flex-1 basis-72 break-words text-ink">{f.name}{f.note && <span className={`block text-sm ${f.kind === 'unread' ? 'text-bad' : 'text-quiet'}`}>{f.note}</span>}</span>
      {f.kind === 'quantities' && (items.some(i => i.source === 'table' && i.ref.endsWith(`[${f.id}]`)) ? <span className="text-sm font-semibold text-ok">In the BOQ</span> : <Button small onClick={async () => { const r = await act(`/files/${f.id}/import`); if (r) toast(`${r.added} lines added to the BOQ`) }}>Add to the BOQ</Button>)}
      {f.kind === 'past estimate' && <Button small onClick={async () => { const r = await act(`/files/${f.id}/rates`); if (r) toast(`${r.added} rates added to your price list`) }}>Add to the price list</Button>}
      <span className="text-sm text-quiet">{f.pages ? `${f.pages} ${f.pages === 1 ? 'page' : 'pages'}` : ''}</span><span className={`w-28 text-right text-sm font-semibold ${f.kind === 'amendment' ? 'text-warn' : f.kind === 'unread' ? 'text-bad' : 'text-ink'}`}>{KIND[f.kind] ?? f.kind}</span></li>)}</ul>}
    {p.files.length > 0 && !busy && <Next p={p} to="reading">See what was read</Next>}
    {drive && <Dialog title="Which folder is this tender?" onClose={() => setDrive(null)}><ul className="divide-y divide-line">{drive.entries.filter(x => x.folder).map(x => <li key={x.id}><button type="button" onClick={() => pull(x.id)} className="w-full rounded-md px-2 py-3 text-left text-ink hover:bg-cobalt-soft">{x.name}</button></li>)}</ul><Button className="mt-5" onClick={() => pull(drive.id)}>Use everything in this link</Button></Dialog>}
  </div>
}

export function Reading({ p, act }: StepProps) {
  const [open, setOpen] = useState<Sheet | null>(null)
  if (!p.files.length) return <Empty title="Nothing to read yet"><Link className="font-semibold text-cobalt underline" to={`/projects/${p.id}/files`}>Add the tender files</Link> first.</Empty>
  const amend = p.files.filter(f => f.kind === 'amendment'), live = p.sheets.filter(s => s.standing === 'current'), old = p.sheets.filter(s => s.standing === 'superseded'), copies = p.sheets.filter(s => s.standing === 'duplicate')
  const blind = live.filter(s => s.src === 'none'), shrunk = live.filter(s => s.w < 1500)
  const at = (s: Sheet) => { const n = p.sheets.find(x => x.id === s.replaced_by); return n ? p.files.find(f => f.id === n.file_id)?.name.split('/').pop() : '' }
  const files = p.files.filter(f => p.sheets.some(s => s.file_id === f.id))
  return <div className="space-y-5">
    {amend.length > 0 && <Notice>There {amend.length === 1 ? 'is 1 amendment' : `are ${amend.length} amendments`} in this package. Amendments change the drawings and specifications, so read them before you rely on a quantity: {amend.map(a => a.name.split('/').pop()).join(', ')}.</Notice>}
    {old.length + copies.length > 0 && <Notice tone="info">{live.length} drawings are in use. {[old.length && `${old.length} were replaced by a later revision`, copies.length && `${copies.length} ${copies.length === 1 ? 'is an extra copy' : 'are extra copies'}`].filter(Boolean).join(' and ')}, so nothing is taken from them.</Notice>}
    {shrunk.length > 0 && <Notice>{shrunk.length} {shrunk.length === 1 ? 'drawing was' : 'drawings were'} saved smaller than full size, so the printed scale is wrong. Esti asks you to calibrate before measuring on {shrunk.length === 1 ? 'it' : 'them'}.</Notice>}
    {blind.length > 0 && !p.job?.running && <Notice>{blind.length} {blind.length === 1 ? 'sheet has' : 'sheets have'} no readable text. You can still measure and count on {blind.length === 1 ? 'it' : 'them'} by hand.</Notice>}
    {files.map(f => <section key={f.id}><h2 className="mb-3 text-[17px]">{f.name.split('/').pop()} <span className="font-normal text-quiet">{p.sheets.find(s => s.file_id === f.id)?.revision}</span></h2><ul className="grid grid-cols-[repeat(auto-fill,minmax(200px,1fr))] gap-4">{p.sheets.filter(s => s.file_id === f.id).map(s => <li key={s.id}>
      <button type="button" onClick={() => setOpen(s)} className="group w-full text-left"><span className="block overflow-hidden rounded-lg bg-white shadow-panel transition group-hover:-translate-y-0.5 group-hover:shadow-lift" style={{ aspectRatio: `${s.w}/${s.h}` }}><img loading="lazy" src={`/api/pages/${s.id}/image?size=420`} alt="" className={`size-full object-contain ${s.standing === 'current' ? '' : 'opacity-35'}`} /></span>
        <strong className="mt-2 block font-semibold text-ink">{sheetName(s)}</strong><span className="line-clamp-2 text-[13px] leading-snug text-quiet">{calm(s.title)}{s.src === 'ocr' && ' (scanned)'}{s.src === 'none' && ' (no text)'}</span></button>
        {s.standing !== 'current' && <p className="mt-1 text-[13px] text-warn">{s.standing === 'superseded' ? 'Replaced' : 'Extra copy'}{at(s) && <span className="text-quiet">. In use: {at(s)}</span>}{s.sheet && <button type="button" disabled={p.job?.running} onClick={() => act(`/pages/${s.id}/use`, 'POST', undefined, `Now using this copy of ${s.sheet}`)} className="block font-medium text-cobalt hover:underline disabled:opacity-40">Use this one instead</button>}</p>}</li>)}</ul></section>)}
    {p.sections.length > 0 && <details className="panel px-5 py-4"><summary className="font-semibold text-ink">{p.sections.length} specification sections</summary><p className="mt-3 columns-2 text-sm sm:columns-4 lg:columns-6">{p.sections.map(s => <span key={s.code} className="block">{s.code}</span>)}</p></details>}
    <Next p={p} to="brief">Continue to the brief</Next>
    {open && <Dialog wide title={`${sheetName(open)} ${calm(open.title)}`} onClose={() => setOpen(null)}><Viewer sheet={open} marks={[]} focus={0} measure={false} /></Dialog>}
  </div>
}

export function Brief({ p, act }: StepProps) {
  const [text, setText] = useState(p.brief), [open, setOpen] = useState<{ fact: Fact; page: any } | null>(null), toast = useToast()
  const show = async (f: Fact) => { try { setOpen({ fact: f, page: await api(`/pages/${f.page_id}`) }) } catch (e: any) { toast(e.message, true) } }
  const can = p.files.some(f => f.kind === 'invitation' || f.kind === 'amendment')
  return <div className="space-y-5"><div className="grid items-start gap-5 lg:grid-cols-[1.5fr_1fr]">
    <section className="panel p-6"><div className="mb-4 flex flex-wrap items-center justify-between gap-3"><h2 className="text-lg">What the tender says</h2>{can && <Button small kind={p.facts.length ? 'plain' : 'main'} disabled={p.job?.running} onClick={() => act(`/projects/${p.id}/brief`)}>{p.facts.length ? 'Read again' : 'Find the key facts'}</Button>}</div>
      {!p.facts.length && <p className="text-quiet">{can ? 'Esti looks for the closing date, bonds, site visits and mandatory requirements. A fact is only listed if its exact wording is in the documents.' : 'No invitation to tender was found in this package.'}</p>}
      <dl className="divide-y divide-line">{p.facts.map(f => <div key={f.id} className="grid gap-x-6 gap-y-1 py-3 sm:grid-cols-[10rem_1fr]"><dt className="text-quiet">{f.label}</dt><dd className="min-w-0"><span className="text-ink">{f.value}</span><button type="button" onClick={() => show(f)} className="mt-0.5 block text-left text-[13px] text-cobalt hover:underline">{f.file.split('/').pop()}, page {f.idx + 1}</button></dd></div>)}</dl></section>
    <section className="panel p-6"><h2 className="text-lg">What you want priced</h2><p className="mb-3 mt-1 text-quiet">This steers the take-off. Leave it empty to cover everything.</p><textarea rows={9} className="field" value={text} onChange={e => setText(e.target.value)} placeholder={'Price demolition, concrete and finishes.\nMechanical and electrical go to subcontractors.\nIgnore phase 4.'} aria-label="What you want priced" /><Button className="mt-3" disabled={text === p.brief} onClick={() => act(`/projects/${p.id}`, 'PATCH', { brief: text }, 'Brief saved')}>Save brief</Button></section>
  </div><Next p={p} to="takeoff">Continue to the take-off</Next>
    {open && <Dialog wide title={open.fact.label} onClose={() => setOpen(null)}><p className="mb-4">“{open.fact.quote}”</p><Viewer sheet={open.page} marks={open.fact.boxes} focus={open.fact.id} measure={false} height="h-[64vh]" /></Dialog>}
  </div>
}
