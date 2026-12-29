// The estimate, built in stages. Each stage saves as it goes, so it can stop and continue.
import * as A from "./ai.js";
import * as L from "./local.js";
import { DIV, num, calcItem, itemQty, totals, wageOf } from "./calc.js";
import { sheetImages, pdfOf } from "./files.js";
import { platform } from "../platform/index.js";

export const STAGES = [["import", "Use your own files", "Reads takeoffs, price lists and forms by their headings.", false], ["read", "Read the tender", "Dates, bid rules, scope, allowances and risks.", true], ["list", "List all the work", "One clean list of items, with the work your takeoff doesn't cover.", true], ["measure", "Measure the drawings", "Claude marks each sheet. Lengths and areas are calculated from the scale.", true], ["quantities", "Fill quantity gaps", "Gives a reasoned allowance to anything that can't be measured.", true], ["wages", "Set labour rates", "Finds hourly costs for the location.", true], ["price", "Price every item", "Your rates first, then labour hours, material and equipment for the rest.", true], ["check", "Check big prices online", "Looks up supplier prices for the materials that cost the most.", true], ["review", "Review the estimate", "Looks for missing work, double counting and odd prices.", true]];
const low = s => String(s || "").toLowerCase().replace(/\W+/g, " ").trim();
const uniq = (a, b, key) => { const seen = new Set(), out = []; for (const x of [...(a || []), ...(b || [])]) { const k = key(x); if (k && !seen.has(k)) { seen.add(k); out.push(x); } } return out; };
const month = () => new Date().toLocaleDateString("en-CA", { month: "long", year: "numeric" });
const chunk = (xs, n) => Array.from({ length: Math.ceil(xs.length / n) }, (_, i) => xs.slice(i * n, i * n + n));

// c: the open tender and how to change it. { t, items, files, pages(fileId), rates, setT, saveItems, delItems, patchFile, newId, nextN, say(text, fraction), signal }
export const run = {
  async import(c) {
    let made = 0; const notes = [], have = new Set(c.items().map(i => low(i.desc) + num(i.qty)));
    for (const f of c.files().filter(f => f.kind === "takeoff" && f.status === "current")) {
      const { items, notes: n } = L.importTakeoff(L.gridOf(c.pages(f.id).map(p => p.text).join("\n"), f.type === "csv"), f.name); notes.push(...n);
      const add = items.filter(i => { const k = low(i.desc) + num(i.qty); if (have.has(k)) return false; have.add(k); return true; }); let k = c.nextN(); await c.saveItems(add.map(i => ({ id: c.newId(), n: k++, checked: false, ...i }))); made += add.length;
    }
    const cf = c.t().client_form; if (cf && !c.items().some(i => i.client_item)) { let k = c.nextN(); const add = L.formItems(cf, DIV); await c.saveItems(add.map(i => ({ id: c.newId(), n: k++, note: "", takeoff: [], prices: [], qty: num(cf.items.find(x => x.no === i.client_item)?.qty), qty_basis: "Quantity on the client's form", checked: false, origin: "client form", ...i }))); made += add.length; }
    if (notes.length) await c.setT({ takeoff_notes: uniq(c.t().takeoff_notes, notes, low) }); return `${made} items from your own files`;
  },
  async read(c) {
    const fs = c.files().filter(f => f.status !== "reference" && f.kind !== "takeoff"), order = { amendment: 0, invitation: 1, "price form": 2, specifications: 3, drawings: 4 }; c.say("Reading the bid documents", .05);
    const r = await A.readTender([...fs].sort((a, b) => (order[a.kind] ?? 6) - (order[b.kind] ?? 6)).map(f => ({ id: f.id, name: f.name, kind: f.kind, text: c.pages(f.id).map(p => p.text).join("\n") })), c.signal), t = c.t();
    for (const x of r.files) { const f = c.files().find(y => y.id === x.id); if (!f.manual) await c.patchFile(f.id, { kind: ["takeoff", "price form"].includes(f.kind) ? f.kind : x.kind, rev: x.rev || f.rev || "", status: f.status === "superseded" ? f.status : x.status, note: f.note || x.note }); }
    const up = { auto: { ...(t.auto || {}) } }; for (const [k, v] of Object.entries(r.project)) if (v && (!t[k] || t[k] === t.auto?.[k])) { up[k] = v; up.auto[k] = v; }
    if (num(t.tax_rate) === null && r.tax) { up.tax_name = r.tax.name; up.tax_rate = r.tax.rate; }
    up.amendments = uniq(t.amendments, r.amendments, x => low(x.no).replace(/^0+/, "") || low(x.change)); up.submission = uniq(t.submission, r.submission, x => low(x.doc).slice(0, 40)); await c.setT(up);
    const { pages } = L.uniquePages(c.files().filter(f => f.status === "current" && f.type === "pdf" && ["specifications", "drawings", "amendment", "report", "other"].includes(f.kind)).sort((a, b) => (order[a.kind] ?? 6) - (order[b.kind] ?? 6)).map(f => ({ ...f, pages: c.pages(f.id) }))), parts = []; let cur = "";
    for (const p of pages.filter(p => L.worthReading(p.text))) { const s = `[${p.f.name}, page ${p.p}]\n${p.text}\n\n`; if (cur.length + s.length > 150000) { parts.push(cur); cur = ""; } cur += s; } if (cur) parts.push(cur);
    const use = parts.slice(0, 8), all = { scope: [], work: [], allowances: [], risks: [], assumptions: [], exclusions: [] }; let done = 0;
    await Promise.all([0, 1].map(async w => { for (let i = w; i < use.length; i += 2) { const q = await A.findWork(use[i], i + 1, use.length, c.signal); for (const k in all) all[k].push(...q[k]); c.say(`Reading specifications and drawings, part ${++done} of ${use.length}`, .15 + .85 * done / use.length); } }));
    await c.setT({ found: { work: all.work.slice(0, 260), allowances: uniq([], all.allowances, x => String(x.amount) + low(x.what).slice(0, 12)) }, scope: all.scope.slice(0, 12), risks: uniq(t.risks, all.risks, x => low(x.risk)).slice(0, 25), assumptions: uniq(t.assumptions, all.assumptions, low).slice(0, 30), exclusions: uniq(t.exclusions, all.exclusions, low).slice(0, 25) });
    return `${use.length} part${use.length === 1 ? "" : "s"} read${parts.length > use.length ? `. ${parts.length - use.length} parts were too long to read` : ""}`;
  },
  async list(c) {
    c.say("Settling the list of work", .3); const t = c.t(), mine = c.items().filter(i => i.origin !== "documents"), form = t.client_form?.items.map(x => ({ no: x.no, desc: x.desc, unit: x.unit, qty: x.qty }));
    const r = await A.buildList(t, t.found?.work || [], t.found?.allowances || [], mine.map(i => ({ item: i.n, desc: i.desc.slice(0, 140), unit: i.unit, qty: itemQty(i) || null })), form, t.takeoff_notes || [], c.signal), have = new Set(c.items().map(i => low(i.desc))); let k = c.nextN();
    await c.saveItems([...r.fill.map(f => { const i = c.items().find(x => x.n === f.item); return i && !itemQty(i) ? { ...i, qty: f.qty, qty_basis: f.qty_basis || "Allowance" } : null; }).filter(Boolean), ...r.items.filter(i => !have.has(low(i.desc))).map(i => ({ id: c.newId(), n: k++, takeoff: [], prices: [], wastage: ["SM", "CM"].includes(i.unit) && ![1, 2].includes(i.div) ? .1 : 0, checked: false, origin: "documents", ...i }))]);
    if (r.scope.length) await c.setT({ scope: r.scope }); return `${r.items.length} items added to the ${mine.length} already there`;
  },
  async measure(c) {
    if (!platform.ai.images) return "Skipped: pictures are not available in this view"; const sheets = c.files().filter(f => f.type === "pdf" && f.status === "current" && f.kind !== "standard").flatMap(f => (f.sheets || []).map(s => ({ f, s }))).filter(x => !x.s.done && L.sheetIsNew(c.pages(x.f.id).find(p => p.p === x.s.p)?.text || "")); let made = 0, done = 0;
    const one = async ({ f, s }) => {
      if (c.signal.aborted) throw { code: "cancelled" }; const { images, tiles } = await sheetImages(f, s.p, Math.min(platform.ai.images, 5)), text = c.pages(f.id).find(p => p.p === s.p)?.text || "", need = i => !i.takeoff?.length && (!num(i.qty) || /allowance|assum|sheet/i.test(i.qty_basis || ""));
      const list = c.items().filter(i => i.unit !== "LS" && ![1].includes(i.div)).map(i => ({ item: i.n, desc: i.desc.slice(0, 110), unit: i.unit, ...(need(i) ? { need: true } : { have: itemQty(i) }) }));
      const r = await A.markSheet({ images, tiles, text, sheet: `${f.name}, page ${s.p}`, scales: L.viewScales(text), items: list, form: c.t().client_form?.items.map(x => ({ no: x.no, desc: x.desc, unit: x.unit })) }, c.signal); made += await applyMarks(c, f, s, r); c.say(`Measured ${++done} of ${sheets.length} sheets`, done / sheets.length);
    };
    c.say(`Measuring ${sheets.length} sheets`, .02); await one0(sheets, 2, one); return `${made} quantit${made === 1 ? "y" : "ies"} from ${sheets.length} sheet${sheets.length === 1 ? "" : "s"}`;
  },
  async quantities(c) {
    const gaps = () => c.items().filter(i => itemQty(i) <= 0), g = gaps(); if (!g.length) return "Every item already has a quantity"; let n = 0;
    for (const b of chunk(g, 40)) { c.say(`Filling ${g.length} quantity gaps`, n / g.length); const r = await A.assumeQty(c.t(), b.map(i => ({ item: i.n, desc: i.desc, unit: i.unit, note: i.note?.slice(0, 160) })), c.items().filter(i => itemQty(i) > 0).map(i => [i.desc.slice(0, 80), itemQty(i), i.unit]), c.signal); await c.saveItems(r.map(x => { const i = c.items().find(y => y.n === x.item); return i && itemQty(i) <= 0 ? { ...i, takeoff: [], qty: x.qty, qty_basis: `Allowance: ${x.why}` } : null; }).filter(Boolean)); n += b.length; }
    return `${g.length - gaps().length} quantities filled as allowances`;
  },
  async wages(c) {
    if (c.t().wages?.length) return "Using the labour rates already set"; if (c.company?.wages?.length) { await c.setT({ wages: c.company.wages }); return "Using your company labour rates"; }
    c.say(`Finding labour costs near ${c.t().location || "the site"}`, .3); let w = await A.findWages(c.t(), month(), c.signal); if (!w.some(x => /carpenter/i.test(x.trade)) || !w.some(x => /labour/i.test(x.trade))) throw { message: "Labour rates came back incomplete. Continue to try again, or type them on the Estimate tab." }; await c.setT({ wages: w }); return `${w.length} trades set. Check them on the Estimate tab`;
  },
  async price(c) {
    const open = () => c.items().filter(i => calcItem(i, c.t()).status === "unpriced"); let mine = 0; const hit = [];
    for (const i of open()) { const m = L.matchLocal(i, c.rates())[0]; if (m && m.score >= .62) { hit.push({ ...i, prices: L.rateToPrices(m.rate, m.conv), note: [i.note, `Priced from your rate "${m.rate.desc.slice(0, 80)}".`].filter(Boolean).join(" ") }); mine++; } } await c.saveItems(hit);
    const go = async (xs, size) => { let n = 0; const total = xs.length; await one0(chunk(xs, size), 2, async b => {
      const r = await A.buildPrices(c.t(), b.map(i => ({ item: i.n, div: i.div, desc: i.desc, unit: i.unit, qty: Math.round(itemQty(i) * 100) / 100, ref: i.ref, note: i.note?.slice(0, 200) })), c.t().wages || [], month(), c.signal);
      await c.saveItems(r.map(x => { const i = c.items().find(y => y.n === x.item); if (!i || calcItem(i, c.t()).status !== "unpriced") return null;
        // A cash allowance printed in the documents is a fixed sum, not an estimate.
        const cash = /cash allowance/i.test(i.desc) && x.prices.find(p => p.covers === "installed"); return cash ? { ...i, prices: [{ ...cash, basis: "Allowance", labour_share: 0, source: "Tender documents" }], low: 1, high: 1, why: x.why } : { ...i, prices: x.prices, low: x.low, high: x.high, why: x.why }; }).filter(Boolean)); n += b.length; c.say(`Priced ${Math.min(n, total)} of ${total} items`, n / total); }); };
    await go(open(), 10); if (open().length) await go(open(), 5); const left = open().length; return `${mine ? `${mine} from your rates. ` : ""}${left ? left > c.items().length / 4 ? `${left} items still need a price. Continue to try them again` : `${left} item${left === 1 ? "" : "s"} could not be priced. Open ${left === 1 ? "it" : "them"} on the Estimate tab` : "Every item has a price"}`;
  },
  async check(c) {
    if (!platform.ai.web) return "Skipped: web search is not available in this view"; const t = c.t(), top = c.items().map(i => { const p = (i.prices || []).find(p => p.basis === "AI estimate" && p.covers === "material"), x = calcItem(i, t); return p && i.prices.every(q => q.basis === "AI estimate") ? { i, p, v: x.matTotal } : null; }).filter(Boolean).sort((a, b) => b.v - a.v).slice(0, 16); let ok = 0, odd = 0, n = 0;
    await one0(chunk(top, 4), 2, async b => {
      const r = await A.checkPrices(t, b.map(({ i, p }) => ({ item: i.n, material: `${i.desc}. ${p.note}`.slice(0, 400), unit: i.unit })), month(), c.signal), out = [];
      for (const q of r) { const x = b.find(y => y.i.n === q.item), now = x && c.items().find(y => y.id === x.i.id); if (!now) continue; const { item, ...row } = q, each = q.price * q.conv * q.fx, ratio = each / x.p.price; if (ratio > 3 || ratio < 1 / 3) { odd++; out.push({ ...now, note: [now.note, `A web price of $${each.toFixed(2)} was far from the estimate, so it was not used: ${q.url}`].filter(Boolean).join(" ") }); continue; } ok++; out.push({ ...now, prices: now.prices.map(p => p.covers === "material" && p.basis === "AI estimate" ? row : p) }); }
      await c.saveItems(out); n += b.length; c.say(`Checked ${Math.min(n, top.length)} of ${top.length} materials`, n / top.length); });
    return `${ok} supplier prices found${odd ? `, ${odd} set aside as unlikely` : ""}`;
  },
  async review(c) {
    c.say("Reviewing the whole estimate", .3); const t = c.t(), T = totals(t, c.items()), r = await A.review(t, c.items().map(i => { const x = T.c.get(i.id); return [i.n, i.div, i.desc.slice(0, 130), +x.qty.toFixed(2), i.unit, +x.unit.toFixed(2), Math.round(x.total), x.status]; }), { direct: Math.round(T.direct), labour: Math.round(T.lab), material: Math.round(T.mat), equipment: Math.round(T.eq), before_tax: Math.round(T.pre), currency: t.currency, notes: t.form_notes }, { risks: (t.risks || []).map(x => x.risk), questions: (t.rfis || []).slice(0, 80).map(x => x.question), notes: t.takeoff_notes }, c.signal);
    await c.setT({ review_note: r.summary, review: r.points, rfis: [...(t.rfis || []).filter(x => x.status !== "Draft"), ...r.rfis], built: new Date().toLocaleDateString("en-CA") }); return `${r.points.length} points to look at`;
  }
};
// Runs a few jobs side by side and stops at the first failure.
async function one0(xs, width, fn) { let i = 0, err; await Promise.all(Array.from({ length: Math.min(width, xs.length) }, async () => { while (i < xs.length && !err) { const x = xs[i++]; try { await fn(x); } catch (e) { err ||= e; } } })); if (err) throw err; }

// Turns Claude's marks into takeoff rows: positions on the page x scale = metres.
export async function applyMarks(c, f, s, r) {
  const pg = await (await pdfOf(f)).getPage(s.p), v = pg.getViewport({ scale: 1 }); const { rows } = marksToRows(r, { w: v.width, h: v.height, cal: f.cal?.[s.p]?.k, ref: r.sheet.no || s.no || `${f.name.replace(/\.pdf$/i, "")} p.${s.p}`, src: { f: f.id, p: s.p, ai: true } }), out = new Map(); let k = c.nextN();
  for (const i of c.items()) if ((i.takeoff || []).some(x => x.src?.ai && x.src.f === f.id && x.src.p === s.p)) out.set(i.id, { ...i, takeoff: i.takeoff.filter(x => !(x.src?.ai && x.src.f === f.id && x.src.p === s.p)) });
  let made = 0; for (const { item, make, row } of rows) {
    let i = item !== null ? c.items().find(x => x.n === item) : null; if (i) i = out.get(i.id) || i; if (!i && make) { i = [...out.values()].find(x => low(x.desc) === low(make.desc)) || { id: c.newId(), n: k++, prices: [], wastage: ["M", "SM", "CM"].includes(make.unit) ? .1 : 0, checked: false, origin: "drawings", ...make, qty: null, takeoff: [] }; } if (!i || !row) continue;
    // A quantity the contractor measured is kept; a drawing only replaces allowances and gaps.
    const own = !i.takeoff?.length && num(i.qty) && !/allowance|assum|sheet/i.test(i.qty_basis || ""); if (own) { const q = itemQty({ takeoff: [row] }); if (Math.abs(q / i.qty - 1) > .15 && i.unit !== "LS") out.set(i.id, { ...i, note: [i.note, `Sheet ${row.ref} suggests ${q.toFixed(1)} ${i.unit}.`].filter(Boolean).join(" ").slice(0, 700) }); continue; }
    out.set(i.id, { ...i, qty: null, qty_basis: row.method, takeoff: [...(i.takeoff || []), row], checked: false }); made++;
  }
  await c.saveItems([...out.values()]); await c.patchFile(f.id, { sheets: c.files().find(x => x.id === f.id).sheets.map(x => x.p === s.p ? { ...x, no: r.sheet.no || x.no, title: r.sheet.title, done: true } : x) }); return made;
}
export function marksToRows(r, { w, h, cal, ref, src }) {
  const rows = [], P = q => q.map(([x, y]) => [Math.round(x / 1000 * w * 10) / 10, Math.round(y / 1000 * h * 10) / 10]), r3 = v => Math.round(v * 1000) / 1000;
  for (const x of r.rows) {
    const row = { desc: x.desc, ref, deduct: x.deduct, src, note: x.evidence }, pts = P(x.points), k = cal || (x.scale ? L.metresPerPoint(x.scale) : null);
    if (x.how === "line" && pts.length > 1 && k) { row.length = r3(pts.slice(1).reduce((a, p, i) => a + Math.hypot(p[0] - pts[i][0], p[1] - pts[i][1]), 0) * k); if (x.height || x.width) row.height = x.height || x.width; }
    else if (x.how === "area" && pts.length > 2 && k) { row.factor = r3(Math.abs(pts.reduce((a, p, i) => { const q = pts[(i + 1) % pts.length]; return a + p[0] * q[1] - q[0] * p[1]; }, 0)) / 2 * k * k); if (x.height) row.height = x.height; }
    else for (const d of ["count", "length", "width", "height"]) if (x[d] > 0) row[d] = x[d];
    if (x.times > 1) { if (row.count) row.count *= x.times; else row.count = x.times; }
    const got = ["count", "length", "width", "height", "factor"].some(d => row[d] > 0); if (["line", "area"].includes(x.how)) { if (row.length || row.factor) { row.geom = { t: x.how === "area" ? "area" : "len", pts: pts.map(p => p.join(",")) }; row.method = cal ? "Marked by Claude, measured to your scale" : `Marked by Claude, measured at 1:${x.scale}`; } }
    else { row.method = { printed: "Printed dimension", schedule: "Schedule", count: "Counted by Claude" }[x.how] || "Printed dimension"; if (x.how === "count" && pts.length) row.geom = { t: "count", pts: pts.map(p => p.join(",")) }; }
    rows.push({ item: x.item, make: x.make, row: got && row.method ? row : null });
  }
  return { rows };
}
export { wageOf };
