// One shared state object. Components read it with useS() and change it through these functions.
import { useSyncExternalStore } from "react";
import { platform, put, patch, del, newId } from "./platform/index.js";
import { aiError } from "./engine/ai.js";
import { calcItem, checks, clientForm, totals } from "./engine/calc.js";

export const TABS = [["package", "Package"], ["estimate", "Estimate"], ["drawings", "Drawings"], ["review", "Review"], ["form", "Client form"], ["rfis", "RFIs and quotes"], ["write", "Write"], ["details", "Details"], ["ask", "Ask"]];
export const TENDER_STATUS = ["Preparing", "Submitted", "Won", "Lost", "No bid"];
export const S = { ready: false, view: "home", tab: "package", tid: null, tenders: null, t: null, items: [], files: [], rates: [], company: {}, text: new Map(), job: null, err: "", late: false, chat: [], toast: null, sheet: { f: null, p: 1 } };
const gone = new Set(); let version = 0, pending = false; const subs = new Set();
export const bump = () => { if (pending) return; pending = true; queueMicrotask(() => { pending = false; version++; subs.forEach(f => f()); }); };
export const useS = () => { useSyncExternalStore(f => (subs.add(f), () => subs.delete(f)), () => version); return S; };

let tt; export const toast = (text, undo) => { S.toast = { text, undo }; clearTimeout(tt); tt = setTimeout(() => { S.toast = null; bump(); }, undo ? 9000 : 5000); bump(); };
export const fail = e => { console.warn(e); return e?.code === "quota_exceeded" ? "Storage is full. Delete an old tender to make room." : e?.code === "invalid_argument" ? "You can view this tender but not change it." : ["unavailable", "revoked", "resource_exhausted"].includes(e?.code) ? "Esti could not save. Check your connection and try again." : aiError(e); };
export const guard = async fn => { try { return await fn(); } catch (e) { toast(fail(e)); } };
export const TP = () => `tenders/${S.tid}`;
export const setT = d => { S.t = { ...S.t, ...structuredClone(d) }; bump(); return patch(TP(), { ...d, updated: Date.now() }); };
export const saveItems = async xs => { if (!xs.length) return; xs.forEach(x => gone.delete(x.id)); for (const it of xs) { const i = S.items.findIndex(x => x.id === it.id); if (i < 0) S.items = [...S.items, it]; else S.items = S.items.map(x => x.id === it.id ? it : x); } bump(); const p = TP(); for (let i = 0; i < xs.length; i += 6) await Promise.all(xs.slice(i, i + 6).map(({ id, ...d }) => put(`${p}/items/${id}`, d))); cache(); };
export const delItems = async ids => { const s = new Set(ids), p = TP(); ids.forEach(i => gone.add(i)); S.items = S.items.filter(i => !s.has(i.id)); bump(); for (let i = 0; i < ids.length; i += 6) await Promise.all(ids.slice(i, i + 6).map(id => del(`${p}/items/${id}`))); cache(); };
export const patchFile = (id, d) => { S.files = S.files.map(f => f.id === id ? { ...f, ...d } : f); bump(); return patch(`${TP()}/files/${id}`, d); };
export const nextN = () => S.items.reduce((m, i) => Math.max(m, i.n || 0), 0) + 1;
export const sorted = () => [...S.items].sort((a, b) => a.div - b.div || (a.section || "").localeCompare(b.section || "") || a.n - b.n);
export const calc = () => { const items = sorted(), T = totals(S.t, items), F = clientForm(S.t, items, T); return { items, T, F, ck: checks(S.t, items, S.files, T, F) }; };
let ct; const cache = () => { clearTimeout(ct); ct = setTimeout(() => { if (!S.t || !S.tid) return; const { T, ck, items } = calc(), n = k => items.filter(i => T.c.get(i.id).status === k).length, m = { price: Math.round(T.pre), mix: [n("priced"), n("ai") + n("allowance"), n("unpriced")], open: ck.filter(c => c.stop).length }; if (JSON.stringify(m) !== JSON.stringify({ price: S.t.price, mix: S.t.mix, open: S.t.open })) { S.t = { ...S.t, ...m }; patch(TP(), m).catch(() => {}); } }, 1200); };
export const setCompany = d => { S.company = { ...S.company, ...d }; bump(); const { id, ...x } = S.company; return guard(() => put("settings/company", x)); };

let offs = [];
export function closeTender() { if (!S.tid) return; S.job?.ctl?.abort(); offs.forEach(f => f()); offs = []; Object.assign(S, { tid: null, t: null, items: [], files: [], text: new Map(), textReady: false, job: null, chat: [], err: "", sheet: { f: null, p: 1 } }); }
export function openTender(id) {
  if (!S.ready) return; if (S.tid === id) { S.t ||= S.tenders?.find(t => t.id === id) || null; return; } closeTender(); S.tid = id; S.t = S.tenders?.find(t => t.id === id) || null; const on = f => (...a) => S.tid === id && f(...a);
  offs.push(platform.watch(`tenders/${id}/items`, on(all => { const d = all.filter(x => !gone.has(x.id)); if (S.job) { const m = new Map(d.map(x => [x.id, x])); S.items.forEach(x => m.set(x.id, x)); S.items = [...m.values()]; } else S.items = d; bump(); cache(); }), on(e => { S.err = fail(e); bump(); })));
  offs.push(platform.watch(`tenders/${id}/files`, on(d => { S.files = [...d].sort((a, b) => (a.added || 0) - (b.added || 0)); bump(); }), () => {}));
  platform.list(`tenders/${id}/text`).then(on(ds => { ds.sort((a, b) => a.k - b.k).forEach(d => { const have = S.text.get(d.f) || []; if (!have.some(p => p.p === d.pages[0]?.p)) S.text.set(d.f, [...have, ...d.pages]); }); S.textReady = true; bump(); })).catch(on(e => { S.err = fail(e); bump(); }));
}
export function route() {
  const h = decodeURIComponent(location.hash.slice(1)) || "home", m = /^t-([a-z0-9]+)-([a-z]+)$/.exec(h), was = S.view + S.tid + S.tab; S.view = m ? "tender" : ["tenders", "rates", "company"].includes(h) ? h : "home";
  if (m) { S.tab = TABS.some(t => t[0] === m[2]) ? m[2] : "package"; openTender(m[1]); } else closeTender(); if (was !== S.view + S.tid + S.tab) scrollTo(0, 0); bump();
}
export async function boot() {
  addEventListener("hashchange", route); route(); await platform.init(); S.ready = true; bump(); const slow = setTimeout(() => { S.late = true; bump(); }, 10000);
  platform.watch("tenders", (d, sure) => { if (sure || d.length) { clearTimeout(slow); S.late = false; S.tenders = d; } if (S.tid) S.t = d.find(x => x.id === S.tid) || S.t; else if (S.view === "tender") route(); bump(); }, e => { clearTimeout(slow); S.err = fail(e); S.tenders ||= []; bump(); });
  platform.watch("rates", d => { S.rates = d; bump(); }, () => {}); platform.watch("settings", d => { S.company = d.find(x => x.id === "company") || {}; bump(); }, () => {}); route();
}
export { platform, put, patch, del, newId, calcItem };
