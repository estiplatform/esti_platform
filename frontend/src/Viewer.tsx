import { Hand, Maximize, Minus, MousePointerClick, Pentagon, Plus, Ruler, Spline } from 'lucide-react'
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { api, num, sheetName, type Box, type Item, type Sheet } from './api'
import { Button, Dialog, useToast } from './ui'

type Pt = [number, number]
type Tool = 'pan' | 'length' | 'area' | 'count' | 'calibrate'
const TOOLS: { id: Tool; name: string; Icon: typeof Hand; help: string }[] = [
  { id: 'pan', name: 'Move', Icon: Hand, help: 'Drag to move, scroll to zoom' },
  { id: 'length', name: 'Length', Icon: Spline, help: 'Click along the line, then press Finish. Hold Shift for straight lines' },
  { id: 'area', name: 'Area', Icon: Pentagon, help: 'Click each corner, then press Finish' },
  { id: 'count', name: 'Count', Icon: MousePointerClick, help: 'Click each item, then press Finish' },
]

export function Viewer({ sheet, marks, focus, shapes = [], divisions, onAdded, measure = true, height = 'h-[72vh]', choices = [], chosen, onChoose }: {
  sheet: Pick<Sheet, 'id' | 'w' | 'h' | 'scales' | 'sheet' | 'idx'>; marks: Box[]; focus: number; shapes?: Item[]; divisions?: Record<string, string>; onAdded?: () => void; measure?: boolean; height?: string; choices?: Box[]; chosen?: Set<number>; onChoose?: (n: number) => void
}) {
  const box = useRef<HTMLDivElement>(null)
  const [view, setView] = useState({ x: 0, y: 0, s: 0 })
  const [smooth, setSmooth] = useState(false)
  const [tool, setTool] = useState<Tool>('pan')
  const [pts, setPts] = useState<Pt[]>([])
  const [hover, setHover] = useState<Pt | null>(null)
  const [scale, setScale] = useState<number | null>(null)
  const [calibrated, setCalibrated] = useState(false)
  const [form, setForm] = useState<'save' | 'calibrate' | null>(null)
  const drag = useRef<{ x: number; y: number; vx: number; vy: number; moved: boolean } | null>(null)
  const toast = useToast()
  const { w, h } = sheet
  const shrunk = w < 1500

  const fit = useCallback(() => {
    const r = box.current?.getBoundingClientRect()
    if (!r || !r.width) return
    const s = Math.min(r.width / w, r.height / h) * .97
    setView({ s, x: (r.width - w * s) / 2, y: (r.height - h * s) / 2 })
  }, [w, h])

  useLayoutEffect(() => {
    setPts([]); setTool('pan'); setCalibrated(false); setScale(!shrunk && sheet.scales.length === 1 ? sheet.scales[0] : null); fit()
  }, [sheet.id]) // eslint-disable-line

  useEffect(() => {
    const r = box.current?.getBoundingClientRect()
    if (!r || !marks.length) return
    const x0 = Math.min(...marks.map(b => b[0])), y0 = Math.min(...marks.map(b => b[1])), x1 = Math.max(...marks.map(b => b[2])), y1 = Math.max(...marks.map(b => b[3]))
    const s = Math.min(r.width / (x1 - x0 + 260), r.height / (y1 - y0 + 180), 2.2)
    setSmooth(true)
    setView({ s, x: r.width / 2 - (x0 + x1) / 2 * s, y: r.height / 2 - (y0 + y1) / 2 * s })
    const t = setTimeout(() => setSmooth(false), 480)
    return () => clearTimeout(t)
  }, [focus, sheet.id]) // eslint-disable-line

  const zoom = useCallback((f: number, cx?: number, cy?: number) => setView(v => {
    const r = box.current!.getBoundingClientRect(), s = Math.min(8, Math.max(.08, v.s * f)), k = s / v.s
    const px = cx ?? r.width / 2, py = cy ?? r.height / 2
    return { s, x: px - (px - v.x) * k, y: py - (py - v.y) * k }
  }), [])

  useEffect(() => {
    const el = box.current!
    const wheel = (e: WheelEvent) => { e.preventDefault(); const r = el.getBoundingClientRect(); zoom(Math.exp(-e.deltaY * .0014), e.clientX - r.left, e.clientY - r.top) }
    el.addEventListener('wheel', wheel, { passive: false })
    return () => el.removeEventListener('wheel', wheel)
  }, [zoom])

  const at = (e: React.PointerEvent): Pt => {
    const r = box.current!.getBoundingClientRect()
    let p: Pt = [(e.clientX - r.left - view.x) / view.s, (e.clientY - r.top - view.y) / view.s]
    const last = pts[pts.length - 1]
    if (e.shiftKey && last && tool !== 'count') p = Math.abs(p[0] - last[0]) > Math.abs(p[1] - last[1]) ? [p[0], last[1]] : [last[0], p[1]]
    return p
  }
  const pick = (t: Tool) => { setTool(t); setPts([]); setHover(null) }
  const down = (e: React.PointerEvent) => { drag.current = { x: e.clientX, y: e.clientY, vx: view.x, vy: view.y, moved: false }; e.currentTarget.setPointerCapture(e.pointerId) }
  const move = (e: React.PointerEvent) => {
    if (tool !== 'pan') setHover(at(e))
    const d = drag.current
    if (!d) return
    if (Math.hypot(e.clientX - d.x, e.clientY - d.y) > 4) d.moved = true
    if (d.moved) setView(v => ({ ...v, x: d.vx + e.clientX - d.x, y: d.vy + e.clientY - d.y }))
  }
  const up = (e: React.PointerEvent) => {
    const d = drag.current; drag.current = null
    if (!d || d.moved) return
    if (tool === 'pan') {
      const [x, y] = at(e), pad = 8 / view.s, n = choices.findIndex(b => x > b[0] - pad && x < b[2] + pad && y > b[1] - pad && y < b[3] + pad)
      if (n >= 0) onChoose?.(n)
      return
    }
    const next = [...pts, at(e)]
    setPts(next)
    if (tool === 'calibrate' && next.length === 2) setForm('calibrate')
  }

  const k = (scale ?? 0) * .0254 / 72
  const len = (p: Pt[]) => p.slice(1).reduce((a, q, i) => a + Math.hypot(q[0] - p[i][0], q[1] - p[i][1]), 0)
  const area = (p: Pt[]) => Math.abs(p.reduce((a, q, i) => { const n = p[(i + 1) % p.length]; return a + q[0] * n[1] - n[0] * q[1] }, 0)) / 2
  const live = tool === 'count' ? `${pts.length} marked` : !scale ? '' : tool === 'length' && pts.length ? `${num(len(hover ? [...pts, hover] : pts) * k)} m` : tool === 'area' && pts.length > 1 ? `${num(area(hover ? [...pts, hover] : pts) * k * k)} m²` : ''
  const ready = pts.length >= (tool === 'length' ? 2 : tool === 'area' ? 3 : 1)
  const line = hover && tool !== 'count' && pts.length ? [...pts, hover] : pts
  const px = 1 / (view.s || 1)

  return <div className={`relative flex flex-col overflow-hidden rounded-[14px] bg-[#dfe2e9] ${height}`}>
    {measure && <div className="z-10 flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-line bg-white px-3 py-2">
      <div className="flex gap-1" role="toolbar" aria-label="Measuring tools">{TOOLS.map(t => <button key={t.id} type="button" aria-pressed={tool === t.id} title={t.help} onClick={() => pick(t.id)}
        className={`flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-[13px] font-semibold transition ${tool === t.id ? 'bg-ink text-white' : 'text-body hover:bg-black/5'}`}><t.Icon size={15} />{t.name}</button>)}</div>
      <label className="flex items-center gap-2 text-[13px]">Scale
        <select className="rounded-md border border-[#cdd2dc] bg-white px-2 py-1" value={calibrated ? 'cal' : scale ?? ''} onChange={e => { setCalibrated(false); setScale(Number(e.target.value) || null) }}>
          <option value="">Not set</option>{calibrated && <option value="cal">Calibrated, 1:{num(Math.round(scale!))}</option>}
          {!shrunk && [...new Set([...sheet.scales, 10, 20, 25, 50, 75, 100, 200, 250, 500])].map(s => <option key={s} value={s}>1:{s}{sheet.scales.includes(s) ? ' (printed)' : ''}</option>)}
        </select></label>
      <button type="button" onClick={() => pick('calibrate')} className={`flex items-center gap-1.5 rounded-md px-2 py-1.5 text-[13px] font-semibold ${tool === 'calibrate' ? 'bg-ink text-white' : 'text-cobalt hover:bg-cobalt-soft'}`}><Ruler size={15} />Calibrate</button>
      {tool !== 'pan' && tool !== 'calibrate' && <div className="ml-auto flex items-center gap-2"><strong className="text-ink">{live}</strong>
        {pts.length > 0 && <Button small kind="quiet" onClick={() => setPts(pts.slice(0, -1))}>Undo point</Button>}
        <Button small kind="main" disabled={!ready || (tool !== 'count' && !scale)} onClick={() => setForm('save')}>Finish</Button></div>}
    </div>}
    <div ref={box} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={() => { drag.current = null }} className="relative min-h-0 flex-1 touch-none overflow-hidden" style={{ cursor: tool === 'pan' ? 'grab' : 'crosshair' }}>
      <div className="absolute left-0 top-0 origin-top-left bg-white shadow-lift" style={{ width: w * view.s, height: h * view.s, transform: `translate(${view.x}px,${view.y}px)`, transition: smooth ? 'all .45s cubic-bezier(.3,.7,.2,1)' : 'none' }}>
        <img key={sheet.id} src={`/api/pages/${sheet.id}/image?size=1800`} alt={`Drawing ${sheetName(sheet)}`} draggable={false} className="absolute inset-0 size-full" />
        {w * view.s > 1900 && <img key={'hi' + sheet.id} src={`/api/pages/${sheet.id}/image?size=4200`} alt="" draggable={false} className="absolute inset-0 size-full" />}
        <svg viewBox={`0 0 ${w} ${h}`} className="absolute inset-0 size-full overflow-visible">
          {marks.map((b, i) => <rect key={`${focus}-${i}`} className="mark" x={b[0] - 4} y={b[1] - 3} width={b[2] - b[0] + 8} height={b[3] - b[1] + 6} rx={2} style={{ animationDelay: `${.3 + Math.min(i, 20) * .025}s` }} />)}
          {choices.map((b, i) => <rect key={'c' + i} x={b[0] - 4} y={b[1] - 3} width={b[2] - b[0] + 8} height={b[3] - b[1] + 6} rx={2} fill="#2342e0" fillOpacity={chosen?.has(i) ? .4 : .08} stroke="#2342e0" strokeWidth={(chosen?.has(i) ? 2.5 : 1) * px} className="cursor-pointer" />)}
          {shapes.map(i => i.shape && (i.shape.kind === 'count' ? i.shape.points.map((p, n) => <circle key={i.id + '-' + n} cx={p[0]} cy={p[1]} r={6 * px} fill="#2342e0" stroke="#fff" strokeWidth={1.5 * px} />)
            : i.shape.kind === 'area' ? <polygon key={i.id} points={i.shape.points.join(' ')} fill="#2342e0" fillOpacity={.16} stroke="#2342e0" strokeWidth={2 * px} />
              : <polyline key={i.id} points={i.shape.points.join(' ')} fill="none" stroke="#2342e0" strokeOpacity={.6} strokeWidth={4 * px} />))}
          {tool === 'area' && line.length > 2 && <polygon points={line.join(' ')} fill="#2342e0" fillOpacity={.15} />}
          {tool !== 'count' && line.length > 1 && <polyline points={line.join(' ')} fill="none" stroke="#2342e0" strokeWidth={2.5 * px} />}
          {pts.map((p, i) => <circle key={i} cx={p[0]} cy={p[1]} r={(tool === 'count' ? 7 : 4) * px} fill="#2342e0" stroke="#fff" strokeWidth={1.5 * px} />)}
        </svg>
      </div>
      {measure && tool !== 'pan' && <p className="pointer-events-none absolute left-3 top-3 max-w-md rounded-lg bg-ink px-3 py-2 text-sm text-white shadow-lift">
        {tool === 'calibrate' ? 'Click both ends of a dimension that is printed on the drawing' : tool !== 'count' && !scale ? (shrunk ? 'This sheet was shrunk, so its printed scale is wrong. Calibrate it first' : 'Set the scale of this view first, or calibrate it') : TOOLS.find(t => t.id === tool)?.help}</p>}
    </div>
    <div className="absolute bottom-3 right-3 flex overflow-hidden rounded-lg bg-white shadow-panel">
      <button type="button" aria-label="Zoom out" className="p-2.5 hover:bg-black/5" onClick={() => zoom(.75)}><Minus size={17} /></button>
      <button type="button" aria-label="Zoom in" className="p-2.5 hover:bg-black/5" onClick={() => zoom(1.35)}><Plus size={17} /></button>
      <button type="button" aria-label="Show the whole sheet" className="p-2.5 hover:bg-black/5" onClick={fit}><Maximize size={17} /></button>
    </div>
    {form === 'calibrate' && <Calibrate paper={len(pts) * .0254 / 72} printed={shrunk ? [] : sheet.scales} onClose={() => { setForm(null); pick('pan') }} onSet={s => { setScale(s); setCalibrated(true) }} />}
    {form === 'save' && divisions && <SaveShape kind={tool} live={live} divisions={divisions} onClose={() => setForm(null)} onSave={async v => {
      try { await api(`/pages/${sheet.id}/measure`, 'POST', { kind: tool, points: pts, scale, calibrated, ...v }); toast('Added to the BOQ'); pick('pan'); setForm(null); onAdded?.() } catch (e: any) { toast(e.message, true) }
    }} />}
  </div>
}

function Calibrate({ paper, printed, onClose, onSet }: { paper: number; printed: number[]; onClose: () => void; onSet: (s: number) => void }) {
  const [v, setV] = useState('')
  const [unit, setUnit] = useState('mm')
  const real = Number(v.replace(/,/g, '')) * (unit === 'mm' ? .001 : 1)
  const s = real > 0 && paper > 0 ? real / paper : 0
  const near = printed.find(p => Math.abs(p - s) / p < .03)
  return <Dialog title="Calibrate this sheet" onClose={onClose}><form onSubmit={e => { e.preventDefault(); if (s) { onSet(near ?? s); onClose() } }} className="space-y-4">
    <label className="block">What length is printed between the two points?<div className="mt-1.5 flex gap-2"><input autoFocus className="field" inputMode="decimal" value={v} onChange={e => setV(e.target.value)} /><select className="field w-24!" value={unit} onChange={e => setUnit(e.target.value)}><option>mm</option><option>m</option></select></div></label>
    {s > 0 && <p className={near ? 'text-ok' : printed.length ? 'text-warn' : ''}>{near ? `This matches the printed scale of 1:${near}.` : `That works out to 1:${num(Math.round(s))}.${printed.length ? ` The sheet prints ${printed.map(p => '1:' + p).join(', ')}, so check your two points.` : ''}`}</p>}
    <Button kind="main" type="submit" disabled={!s}>Use this scale</Button></form></Dialog>
}

function SaveShape({ kind, live, divisions, onClose, onSave }: { kind: Tool; live: string; divisions: Record<string, string>; onClose: () => void; onSave: (v: any) => void }) {
  const [d, setD] = useState(''), [div, setDiv] = useState('09'), [ht, setHt] = useState('')
  return <Dialog title={`Add ${live} to the BOQ`} onClose={onClose}><form className="space-y-4" onSubmit={e => { e.preventDefault(); onSave({ description: d, division: div, height: Number(ht) || null }) }}>
    <label className="block">What is it?<input autoFocus required minLength={2} className="field mt-1.5" placeholder={kind === 'count' ? 'Interior door, type 137A' : kind === 'area' ? 'Floor tile' : 'Gypsum board partition'} value={d} onChange={e => setD(e.target.value)} /></label>
    <label className="block">Trade<select className="field mt-1.5" value={div} onChange={e => setDiv(e.target.value)}>{Object.entries(divisions).map(([k, v]) => <option key={k} value={k}>{k} {v}</option>)}</select></label>
    {kind !== 'count' && <label className="block">{kind === 'length' ? 'Height in metres, to turn it into a wall area (optional)' : 'Depth in metres, to turn it into a volume (optional)'}<input className="field mt-1.5" inputMode="decimal" value={ht} onChange={e => setHt(e.target.value)} /></label>}
    <Button kind="main" type="submit">Add to the BOQ</Button></form></Dialog>
}
