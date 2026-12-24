import { AlertTriangle, Check, CircleDashed, X } from 'lucide-react'
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from 'react'
import type { Job, Status } from './api'

type B = ButtonHTMLAttributes<HTMLButtonElement> & { kind?: 'main' | 'plain' | 'quiet'; small?: boolean }
export function Button({ kind = 'plain', small, className = '', ...p }: B) {
  const k = {
    main: 'bg-ink text-white shadow-[0_8px_18px_-8px_rgb(0_0_0/.5)] hover:bg-cobalt',
    plain: 'bg-white text-ink border border-[#cdd2dc] hover:border-ink',
    quiet: 'text-body hover:bg-black/5',
  }[kind]
  return <button type="button" {...p} className={`inline-flex shrink-0 items-center justify-center gap-2 rounded-lg font-semibold transition active:translate-y-px disabled:pointer-events-none disabled:opacity-40 ${small ? 'px-2.5 py-1.5 text-[13px]' : 'px-4 py-2.5'} ${k} ${className}`} />
}

export const STATUS: Record<Status, { name: string; help: string; cls: string; Icon: typeof Check }> = {
  confirmed: { name: 'Confirmed', help: 'Every number is printed in the documents, or you entered it', cls: 'bg-ok-soft text-ok', Icon: Check },
  estimate: { name: 'Estimate', help: 'Worked out from real numbers, but needs your check', cls: 'bg-warn-soft text-warn', Icon: AlertTriangle },
  scope: { name: 'Scope only', help: 'The work is required, but its quantity could not be proven', cls: 'bg-[#e8eaf0] text-body', Icon: CircleDashed },
}
export function StatusTag({ status }: { status: Status }) {
  const s = STATUS[status]
  return <span title={s.help} className={`inline-flex items-center gap-1 whitespace-nowrap rounded-md px-2 py-0.5 text-[12.5px] font-semibold ${s.cls}`}><s.Icon size={13} strokeWidth={2.6} />{s.name}</span>
}

const JOB: Record<string, string> = { reading: 'Reading the documents', ocr: 'Reading scanned sheets', takeoff: 'Taking off quantities', brief: 'Reading the invitation', download: 'Downloading from Google Drive' }
export function Progress({ job, onStop }: { job: Job; onStop?: () => void }) {
  if (!job?.running) return null
  const known = job.total > 0
  return <div role="status" className="panel flex items-center gap-5 px-5 py-4">
    <div className="min-w-0 flex-1">
      <div className="flex justify-between gap-4 font-semibold text-ink"><span>{JOB[job.kind] ?? 'Working'}</span>{known && <span>{Math.min(job.done + 1, job.total)} of {job.total}</span>}</div>
      <div className="my-2 h-1.5 overflow-hidden rounded-full bg-line">
        {known && job.done ? <div className="h-full rounded-full bg-cobalt transition-[width] duration-500" style={{ width: `${(job.done / job.total) * 100}%` }} />
          : <div className="h-full w-1/4 rounded-full bg-cobalt" style={{ animation: 'slide 1.6s ease-in-out infinite' }} />}
      </div>
      <p className="truncate text-sm text-quiet">{job.message || 'Starting'}</p>
    </div>
    {onStop && ['takeoff', 'ocr', 'download'].includes(job.kind) && <Button small onClick={onStop}>Stop</Button>}
  </div>
}

export function Notice({ tone = 'warn', children, action }: { tone?: 'warn' | 'bad' | 'info'; children: ReactNode; action?: ReactNode }) {
  const c = { warn: 'bg-warn-soft text-warn', bad: 'bg-bad-soft text-bad', info: 'bg-cobalt-soft text-[#1b2f9e]' }[tone]
  return <div className={`flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl px-4 py-3 ${c}`}><div className="min-w-0 flex-1 basis-72">{children}</div>{action}</div>
}

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return <div className="panel flex flex-col items-start gap-3 px-8 py-10"><h3 className="text-lg">{title}</h3><div className="max-w-xl text-quiet">{children}</div>{action}</div>
}

export function Dialog({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => { const d = ref.current; if (d && !d.open) d.showModal() }, [])
  return <dialog ref={ref} onClose={onClose} onClick={e => e.target === ref.current && ref.current?.close()} aria-label={title}
    className={`m-auto max-h-[92vh] w-[calc(100vw-32px)] rounded-2xl bg-white p-0 text-body shadow-lift backdrop:bg-black/45 ${wide ? 'max-w-6xl' : 'max-w-xl'}`}>
    <div className="flex items-center justify-between gap-4 border-b border-line px-6 py-4"><h2 className="text-lg">{title}</h2>
      <button aria-label="Close" onClick={() => ref.current?.close()} className="rounded-md p-1.5 hover:bg-black/5"><X size={19} /></button></div>
    <div className="p-6">{children}</div>
  </dialog>
}

const ToastCtx = createContext<(m: string, bad?: boolean) => void>(() => {})
export const useToast = () => useContext(ToastCtx)
export function Toasts({ children }: { children: ReactNode }) {
  const [t, setT] = useState<{ m: string; bad?: boolean } | null>(null)
  const timer = useRef(0)
  const show = useCallback((m: string, bad?: boolean) => { setT({ m, bad }); clearTimeout(timer.current); timer.current = window.setTimeout(() => setT(null), bad ? 8000 : 3500) }, [])
  return <ToastCtx.Provider value={show}>{children}
    <div aria-live="polite" className="pointer-events-none fixed inset-x-0 bottom-6 z-50 flex justify-center px-4">{t && <div className={`rounded-xl px-5 py-3 font-medium text-white shadow-lift ${t.bad ? 'bg-bad' : 'bg-ink'}`}>{t.m}</div>}</div>
  </ToastCtx.Provider>
}

/** An input that saves when you leave it or press Enter. */
export function Edit({ value, onSave, number, className = '', label, placeholder, lines }: { lines?: boolean; value: string | number | null; onSave: (v: any) => void; number?: boolean; className?: string; label: string; placeholder?: string }) {
  const [v, setV] = useState(value ?? '')
  const [was, setWas] = useState(value)
  if (was !== value) { setWas(value); setV(value ?? '') }
  const save = () => {
    const s = String(v).trim()
    if (s === String(value ?? '')) return
    if (number) { const n = s === '' ? null : Number(s.replace(/,/g, '')); if (n !== null && (Number.isNaN(n) || n < 0)) { setV(value ?? ''); return } onSave(n) }
    else if (s) onSave(s); else setV(value ?? '')
  }
  if (lines) return <textarea rows={1} aria-label={label} value={v} onChange={e => setV(e.target.value)} onBlur={save} onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); e.currentTarget.blur() } }} className={`cell block resize-none [field-sizing:content] ${className}`} />
  return <input aria-label={label} placeholder={placeholder} inputMode={number ? 'decimal' : undefined} value={v} onChange={e => setV(e.target.value)} onBlur={save}
    onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.blur(); if (e.key === 'Escape') setV(value ?? '') }} className={`cell ${number ? 'text-right' : ''} ${className}`} />
}
