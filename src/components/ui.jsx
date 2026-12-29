import { useEffect, useId, useRef, useState } from "react";
import { STATUS } from "../engine/calc.js";
import { S, bump, useS } from "../state.js";

export const cash = (v, d = 0) => "$" + Number(v || 0).toLocaleString("en-CA", { minimumFractionDigits: d, maximumFractionDigits: d });
export const qty = v => Number(v || 0).toLocaleString("en-CA", { maximumFractionDigits: 2 });
export const cx = (...a) => a.filter(Boolean).join(" ");
export const Hatch = ({ kind }) => <s className={cx("sw", { priced: "solid", ai: "dots", allowance: "diag", unpriced: "none" }[kind] || kind)} />;
export const Pill = ({ kind }) => <span className="pill"><Hatch kind={kind} />{STATUS[kind]}</span>;

// An input that saves when you leave it or press Enter, so typing is never interrupted.
export function Input({ value, onSave, area, label, wide, className, ...p }) {
  const [v, set] = useState(value ?? ""), [on, focus] = useState(false), id = useId(), last = useRef(value); useEffect(() => { if (!on && last.current !== value) { set(value ?? ""); last.current = value; } }, [value, on]);
  const save = () => { focus(false); if (String(v) !== String(value ?? "")) { last.current = value; if (onSave(typeof v === "string" ? v.trim() : v) === false) set(value ?? ""); } };
  const T = area ? "textarea" : "input", el = <T id={id} className={className} value={v} onFocus={() => focus(true)} onChange={e => set(e.target.value)} onBlur={save} onKeyDown={e => { if (e.key === "Enter" && !area) e.currentTarget.blur(); if (e.key === "Escape") { set(value ?? ""); } }} {...p} />;
  return label ? <label className={wide ? "w" : ""} htmlFor={id}>{label}{el}</label> : el;
}
export const asNum = v => { const s = String(v ?? "").replace(/[,\s$%]/g, ""); if (!s) return null; const n = Number(s); return Number.isFinite(n) ? n : undefined; };
export const Num = ({ value, onSave, pct, ...p }) => <Input inputMode="decimal" {...p} value={value === null || value === undefined || value === "" ? "" : pct ? +(value * 100).toFixed(4) : value} onSave={v => { const n = asNum(v); if (n === undefined) return false; onSave(n === null ? null : pct ? n / 100 : n); }} />;
export const Select = ({ value, onSave, options, label, wide, ...p }) => { const id = useId(), el = <select id={id} value={value ?? ""} onChange={e => onSave(e.target.value)} {...p}>{options.map(o => { const [k, n] = Array.isArray(o) ? o : [o, o]; return <option key={k} value={k}>{n}</option>; })}</select>; return label ? <label className={wide ? "w" : ""} htmlFor={id}>{label}{el}</label> : el; };
export const Check = ({ checked, onSave, children }) => <label className="ck"><input type="checkbox" checked={!!checked} onChange={e => onSave(e.target.checked)} />{children}</label>;
export const Bar = ({ value }) => <div className="prog" role="progressbar" aria-valuenow={Math.round(value * 100)} aria-valuemin={0} aria-valuemax={100}><i style={{ width: `${Math.round(value * 100)}%` }} /></div>;

export function Dialog({ title, small, onClose, children, footer }) {
  const ref = useRef(); useEffect(() => { const d = ref.current; if (!d.open) d.showModal(); return () => d.open && d.close(); }, []);
  return <dialog ref={ref} className={small ? "small" : ""} onCancel={e => { e.preventDefault(); onClose(); }} aria-label={title}><div className="dh"><h2>{title}</h2><button type="button" onClick={onClose}>Close</button></div><div className="db">{children}</div>{footer && <div className="df">{footer}</div>}</dialog>;
}
export function Ask({ title, text, ok, onOk, onClose, children }) { const [err, set] = useState(""), [busy, go] = useState(false); return <Dialog small title={title} onClose={onClose} footer={<><button className="ghost" onClick={onClose}>Cancel</button><button disabled={busy} onClick={async () => { go(true); try { await onOk(); onClose(); } catch (e) { set(e?.message || "That did not work. Try again."); go(false); } }}>{ok}</button></>}>{text && <p>{text}</p>}{children}{err && <p className="note err" role="alert">{err}</p>}</Dialog>; }
export function Toast() { const { toast: t } = useS(); return <div id="toast" className={t ? "on" : ""} role="status" aria-live="polite">{t && <><span>{t.text}</span>{t.undo && <button onClick={() => { t.undo(); S.toast = null; bump(); }}>Undo</button>}</>}</div>; }
export function FileButton({ children, accept, multiple, onFiles, ghost }) { const r = useRef(); return <><button type="button" className={ghost ? "ghost" : ""} onClick={() => r.current.click()}>{children}</button><input ref={r} type="file" accept={accept} multiple={multiple} tabIndex={-1} aria-label={typeof children === "string" ? children : "Files"} onChange={e => { const f = [...e.target.files]; e.target.value = ""; if (f.length) onFiles(f); }} /></>; }
export function Drop({ big, title, text, onFiles }) { const [over, set] = useState(false); return <div className={cx("drop", !big && "sm", over && "over")} onDragOver={e => { e.preventDefault(); set(true); }} onDragLeave={() => set(false)} onDrop={e => { e.preventDefault(); set(false); if (e.dataTransfer.files.length) onFiles([...e.dataTransfer.files]); }}><div>{big ? <h2>{title}</h2> : <b>{title}</b>}<p>{text}</p></div><FileButton multiple accept=".pdf,.xlsx,.csv,.zip" onFiles={onFiles}>Choose files</FileButton></div>; }
export const stopJob = () => { const j = S.job; if (!j) return; j.ctl?.abort(); S.job = { ...j, text: "Stopping…" }; bump(); };
