// What the buttons do: adding files, building the estimate, downloads.
import { S, bump, calc, delItems, fail, guard, newId, nextN, patchFile, platform, put, saveItems, setT, toast, TP, del } from "./state.js";
import * as L from "./engine/local.js";
import { run, STAGES } from "./engine/pipeline.js";
import { book, bytesOf, readPdf, readRates, readXlsx, remember } from "./engine/files.js";
import { num } from "./engine/calc.js";

export const today = () => new Date().toLocaleDateString("en-CA");
export async function newTender(files) {
  const id = newId(), c = S.company, d = { name: "New tender", status: "Preparing", currency: c.currency || "CAD", tax_name: c.tax_name || "", tax_rate: num(c.tax_rate), markups: c.markups?.length ? c.markups : [{ name: "Insurance and bonds", rate: null, base: "direct" }, { name: "Contingency", rate: null, base: "direct" }, { name: "Overhead and profit", rate: null, base: "running" }], created: Date.now(), updated: Date.now() };
  await guard(async () => { await put("tenders/" + id, d); if (!S.tenders?.some(t => t.id === id)) S.tenders = [...(S.tenders || []), { ...d, id }]; location.hash = `t-${id}-package`; if (files?.length) setTimeout(() => addFiles(files), 80); });
}
const setJob = j => { S.job = j; bump(); };

export async function addFiles(fl) {
  if (S.job) return toast("Wait for the current step to finish, or stop it."); const tid = S.tid, ctl = new AbortController(), P = TP(), say = (text, frac) => setJob({ k: "files", text, frac, ctl }), skipped = []; say("Opening files", 0);
  try {
    const fs = []; for (const f of fl) { if (/\.zip$/i.test(f.name)) { const Z = (await import("jszip")).default, z = await Z.loadAsync(await f.arrayBuffer()); for (const e of Object.values(z.files)) if (!e.dir && !/__MACOSX|\/\./.test(e.name)) fs.push({ name: e.name.split("/").pop(), bytes: await e.async("uint8array") }); } else fs.push({ name: f.name, bytes: new Uint8Array(await f.arrayBuffer()) }); }
    const added = []; let form = null;
    for (let i = 0; i < fs.length; i++) {
      const { name, bytes } = fs[i], ext = /\.(\w+)$/.exec(name)?.[1].toLowerCase(); if (ctl.signal.aborted || S.tid !== tid) break; if (!["pdf", "xlsx", "csv"].includes(ext)) { skipped.push(name); continue; }
      const again = S.files.find(f => f.name === name && f.size === bytes.length); if (again) { remember(again.id, bytes); if (!again.asset && platform.storesExcel) await patchFile(again.id, { asset: await platform.upload(new Blob([bytes]), name) }); skipped.push(name + " (already here)"); continue; }
      const id = newId(), f = { id, name, type: ext, size: bytes.length, added: Date.now() + i, status: "current" }; remember(id, bytes); const at = i / fs.length; say(`Reading ${name}`, at); let pages = [];
      try { if (ext === "pdf") pages = await readPdf(f, (p, n) => say(`Reading ${name}, page ${p} of ${n}`, at + p / n / fs.length)); else if (ext === "xlsx") { pages = [{ p: 1, text: await readXlsx(f) }]; const pf = L.parseForm(await book(bytes)); if (pf && !form) form = { ...pf, file: id }; } else pages = [{ p: 1, text: new TextDecoder().decode(bytes).slice(0, 400000) }]; } catch (e) { console.warn(e); f.note = e?.name === "PasswordException" ? "This PDF needs a password" : "This file could not be read"; f.status = "reference"; }
      Object.assign(f, L.classify(name, pages)); if (form?.file === id && f.kind !== "takeoff") f.kind = "price form"; else if (form?.file === id) form = null;
      if (ext !== "pdf" && f.kind !== "price form") { const n = L.importTakeoff(L.gridOf(pages.map(p => p.text).join("\n"), ext === "csv"), name).items.length; if (n > 2) { f.kind = "takeoff"; f.rows = n; } }
      if (["standard"].includes(f.kind)) f.note = "General standard, so it is not used to list work"; f.pagesN = ext === "pdf" ? pages.length : 0; f.scan = ext === "pdf" && pages.length > 0 && pages.reduce((n, p) => n + p.text.length, 0) < 50 * pages.length;
      if (ext === "pdf") f.sheets = pages.filter(p => p.big).slice(0, 400).map(p => ({ p: p.p, no: p.no || L.sheetNo(p.text.slice(-900)), scale: L.scaleOf(p.text) }));
      try { f.asset = await platform.upload(new Blob([bytes], { type: { pdf: "application/pdf", csv: "text/csv", xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" }[ext] }), name); } catch (e) { console.warn(e); f.asset = null; }
      S.text.set(id, pages); let k = 0, part = [], n = 0; const flush = async () => { if (part.length) await put(`${P}/text/${id}-${k}`, { f: id, k: k++, pages: part }); part = []; n = 0; }; for (const p of pages) { let t = p.text; do { const q = { ...p, text: t.slice(0, 60000) }, z = new Blob([q.text]).size; if (n + z > 170000) await flush(); part.push(q); n += z; t = t.slice(60000); } while (t && ext !== "pdf"); } await flush();
      const { id: _, ...doc } = f; await put(`${P}/files/${id}`, doc); if (!S.files.some(x => x.id === id)) S.files = [...S.files, f]; added.push(f); bump();
    }
    if (S.tid !== tid) return; for (const s of L.supersede(S.files)) await patchFile(s.id, { status: s.status, note: s.note });
    const nums = {}; S.files.forEach(f => { const m = /\b[A-Z]{2,3}-?\d{3,4}-\d+(?:-\d+)*\b/.exec(f.name)?.[0]; if (m) (nums[m] ||= []).push(f); }); const top = Object.keys(nums).sort((a, b) => (nums[b].some(f => f.kind === "invitation") - nums[a].some(f => f.kind === "invitation")) || nums[b].length - nums[a].length); if (top.length > 1) for (const k of top.slice(1)) for (const f of nums[k]) if (!f.note) await patchFile(f.id, { note: `File name shows ${k}, but the tender is ${top[0]}` });
    const up = {}; if (top[0] && !S.t.number) up.number = top[0]; if (!S.t.closing) { const m = added.filter(f => ["invitation", "amendment"].includes(f.kind)).map(f => L.findDates((S.text.get(f.id) || []).map(p => p.text).join("\n")).closing).filter(Boolean); if (m.length) up.closing = m.at(-1); }
    if (S.t.name === "New tender" && added[0]) up.name = (added.find(f => f.kind === "invitation") || added[0]).name.replace(/\.\w+$/, "").replace(/^\d+[. ]+/, "").slice(0, 100); if (form && !S.t.client_form) up.client_form = form; if (Object.keys(up).length) { const { client_form, ...a } = up; await setT({ ...up, auto: { ...(S.t.auto || {}), ...a } }); }
    const tk = added.filter(f => f.kind === "takeoff"); toast([added.length && `${added.length} file${added.length === 1 ? "" : "s"} added`, tk.length && `Takeoff found with ${Math.max(...tk.map(f => f.rows || 0))} rows`, up.client_form && `Price form read, ${form.items.length} items`, skipped.length && `Skipped ${skipped.slice(0, 3).join(", ")}`].filter(Boolean).join(". ") + ".");
  } catch (e) { S.err = fail(e); } finally { if (S.job?.k === "files") setJob(null); }
}

// Saving merges into the stored record, so a cleared stage is written as null, not left out.
const stagesOf = done => Object.fromEntries(STAGES.map(([k]) => [k, done[k] || null]));
// Runs the stages in order from the first one that is not done.
export async function build(from) {
  if (S.job) return; const ctl = new AbortController(), tid = S.tid; S.err = ""; const keys = STAGES.map(s => s[0]); let done = { ...(S.t.stages || {}) }; if (from) for (const k of keys.slice(keys.indexOf(from))) delete done[k];
  const c = { t: () => S.t, items: () => S.items, files: () => S.files, pages: id => S.text.get(id) || [], rates: () => S.rates, company: S.company, setT, saveItems, patchFile, newId, nextN, signal: ctl.signal, say: () => {} };
  try {
    setJob({ k: "build", text: "Opening the files", frac: 0, ctl }); for (let i = 0; !S.textReady && i < 150 && !ctl.signal.aborted; i++) await new Promise(r => setTimeout(r, 200)); if (S.tid !== tid) return; if (!S.textReady && !ctl.signal.aborted) throw { message: "The text of your files did not load. Reload the page and try again." };
    if (from) await setT({ stages: stagesOf(done) });
    for (const [k, title, , ai] of STAGES) {
      if (done[k] || S.tid !== tid) continue; if (ctl.signal.aborted) throw { code: "cancelled" }; if (ai && !platform.ai.ready) throw { code: platform.name === "local" ? "no_key" : "not_granted" };
      const at = keys.indexOf(k); c.say = (text, f = 0) => { if (S.tid === tid && !ctl.signal.aborted) setJob({ k: "build", stage: k, text, frac: (at + Math.min(1, f)) / keys.length, ctl }); }; c.say(title, 0); const note = await run[k](c); if (S.tid !== tid) return; done = { ...done, [k]: note || "Done" }; if (/still need a price/.test(note)) { await setT({ stages: stagesOf({ ...done, [k]: null }) }); throw { message: note }; } await setT({ stages: stagesOf(done) });
    }
    toast("The estimate is ready for your review.");
  } catch (e) { if (S.tid !== tid) return; if (e?.code === "cancelled") toast("Stopped. What was finished is saved."); else { S.err = fail(e); toast(S.err); } } finally { if (S.job?.k === "build") setJob(null); }
}
// Clears Esti's own unchecked draft, then builds again. Your items, prices and files stay.
export async function rebuild() {
  const drop = S.items.filter(i => i.checked === false && i.origin !== "you").map(i => i.id); setJob({ k: "clear", text: "Clearing the old draft", frac: 0, ctl: new AbortController() });
  try { await delItems(drop); for (const f of S.files) { const kind = f.manual ? f.kind : (k => k === "other" ? f.kind : k)(L.classify(f.name, []).kind); await patchFile(f.id, { kind, note: "", ...(f.sheets ? { sheets: f.sheets.map(({ done, ...s }) => s) } : {}) }); } await setT({ stages: stagesOf({}), review: [], review_note: "", found: null, rfis: (S.t.rfis || []).filter(x => x.status !== "Draft"), risks: [], assumptions: [], exclusions: [], submission: (S.t.submission || []).filter(x => x.done), takeoff_notes: [], scope: [] }); } catch (e) { S.err = fail(e); } finally { setJob(null); } if (!S.err) await build();
}
export async function single(key, fn) { if (S.job) return; const ctl = new AbortController(); setJob({ k: key, text: "", frac: 0, ctl }); try { return await fn(ctl.signal); } catch (e) { toast(fail(e)); } finally { if (S.job?.k === key) setJob(null); } }

export async function download(kind, extra) {
  await guard(async () => {
    toast("Preparing the file…"); const X = await import("./engine/exports.js"), { items, T, F, ck } = calc(), t = S.t, base = X.fileName(t.name), draft = ck.some(c => c.stop) ? "DRAFT " : "", co = S.company.name; let blob, name;
    if (kind === "xlsx") [blob, name] = [await X.estimateXlsx(t, items, S.files, T, F, ck, co), `${draft}${base} Estimate.xlsx`]; if (kind === "report") [blob, name] = [await X.reportDocx(t, items, T, F, ck, co), `${draft}${base} Tender Estimate Report.docx`]; if (kind === "rfi") [blob, name] = [await X.rfiDocx(t, co), `${base} RFIs and Quote Requests.docx`]; if (kind === "letter") [blob, name] = [await X.letterDocx(t, extra.title, extra.text, co), `${base} ${extra.title}.docx`];
    if (kind === "form") { const f = S.files.find(x => x.id === t.client_form.file); if (!f) throw { message: "The client's form was removed. Add it again on the Package tab." }; const no = F.rows.find(r => !r.unit_price); if (no) throw { message: `Form item ${no.no} has no price. ${no.mine.length ? "Give its work a quantity and a price" : "Link an estimate item to it"}, then fill the form.` }; [blob, name] = [await X.filledForm(await bytesOf(f), t.client_form, F, co), `${draft}${f.name.replace(/\.xlsx$/i, "")} filled.xlsx`]; }
    toast(await platform.save(name, blob) ? `Saved ${name}` : "Download cancelled.");
  });
}
export async function importRates(f) { await guard(async () => { toast("Reading rates…"); const rs = await readRates(f.name, new Uint8Array(await f.arrayBuffer())); if (!rs.length) throw { message: "No rates found. The sheet needs headings for description, unit and price." }; const have = new Set(S.rates.map(r => r.desc + r.unit + r.source)), add = rs.filter(r => !have.has(r.desc + r.unit + r.source)).slice(0, 1500); for (let i = 0; i < add.length; i += 8) await Promise.all(add.slice(i, i + 8).map(r => put("rates/" + newId(), { ...r, basis: "Past estimate" }))); toast(`${add.length} rates imported from ${f.name}.`); }); }
export async function removeFile(f) { S.files = S.files.filter(x => x.id !== f.id); S.text.delete(f.id); bump(); await del(`${TP()}/files/${f.id}`); for (const d of await platform.list(`${TP()}/text`)) if (d.f === f.id) await del(`${TP()}/text/${d.id}`); platform.dropFile(f.asset); if (S.t.client_form?.file === f.id) await setT({ client_form: null }); }
export async function removeTender() { const p = TP(), id = S.tid; for (const c of ["items", "files", "text"]) for (const d of await platform.list(`${p}/${c}`)) { if (c === "files") platform.dropFile(d.asset); await del(`${p}/${c}/${d.id}`); } await del(p); S.tenders = S.tenders.filter(t => t.id !== id); location.hash = "tenders"; toast("Tender deleted."); }
