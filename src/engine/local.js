// Work done by plain code, so Claude is only asked for what needs judgement.
import { num } from "./calc.js";
const KINDS = [["takeoff", /take-?off|\bboq\b|bill of (quant|material)|quantities|\bestimate\b/i], ["contract", /\bccdc\b|general conditions|stipulated price contract|\bcontract\b/i], ["standard", /design requirements|technical standards|design (guide|manual|standard)|guidelines?\b/i], ["amendment", /\bamend(ment)?\b|\bsol amend\b|addend(um|a)/i], ["price form", /price (table|form)|pricing|bid form|schedule of (prices|quantities)/i], ["security", /\bsrcl\b|security req/i], ["invitation", /invitation|\bitt\b|\brfb\b|\brfp\b|\brft\b|instructions? to (bid|tender)/i], ["drawings", /drawing|\bdwgs?\b|\bplans?\b|\bifc\b|\bift\b/i], ["specifications", /\bspecs?\b|specification/i], ["report", /report|geotech|hazmat|hazardous|assessment|survey/i], ["form", /\bform\b|appendix|annex|certificat/i]];
export function classify(name, pages) {
  const base = name.replace(/\.[a-z]+$/i, ""), kinds = KINDS.filter(k => k[1].test(base)).map(k => k[0]);
  let kind = kinds[0] || "other"; if (kind === "takeoff" && !/\.(xlsx|csv)$/i.test(name)) kind = kinds[1] || "other"; if (kind === "contract" && kinds.includes("amendment")) kind = "amendment";
  if (kinds.includes("specifications") && kinds.includes("drawings") && kind !== "amendment") kind = "specifications";
  if (kind === "other" && pages?.length) { const big = pages.filter(p => p.big).length; if (big > pages.length / 2) kind = "drawings"; else { const t = pages.slice(0, 3).map(p => p.text).join(" "); kind = KINDS.find(k => k[1].test(t.slice(0, 1500)))?.[0] || "other"; } }
  const rev = /\brev(?:ision)?\.?[\s_-]*([0-9]+|[A-Z])\b/i.exec(base)?.[1] || (kind === "amendment" ? /(\d{1,3})\s*$/.exec(base)?.[1] || "" : "");
  return { kind, rev };
}
const stem = n => n.replace(/\.[a-z]+$/i, "").replace(/\brev(?:ision)?\.?[\s_-]*\w+\b/ig, "").replace(/[^a-z0-9]+/ig, " ").trim().toLowerCase();
// Same name, higher revision: the older one is superseded.
export function supersede(files) {
  const out = [], by = {};
  for (const f of files) (by[stem(f.name)] ||= []).push(f);
  for (const g of Object.values(by)) { if (g.length < 2 || g[0].kind === "amendment") continue; const v = f => /^\d+$/.test(f.rev || "") ? +f.rev : f.rev ? f.rev.charCodeAt(0) - 64 : 0; const top = Math.max(...g.map(v)); if (g.some(f => v(f) < top)) for (const f of g) if (v(f) < top && f.status !== "superseded") out.push({ id: f.id, status: "superseded", note: `Replaced by ${g.find(x => v(x) === top).name}` }); }
  return out;
}
const MON = "jan feb mar apr may jun jul aug sep oct nov dec".split(" ");
export function findDates(text) {
  const m = /(?:closing|closes?|bids? (?:must be|are) (?:received|due)|solicitation closes)[^]{0,160}?(?:(20\d\d)[-/](\d\d?)[-/](\d\d?)|\b([A-Z][a-z]{2,8})\.? (\d{1,2})(?:st|nd|rd|th)?,? (20\d\d))([^\n]{0,40})/i.exec(text);
  if (!m) return {}; const p = n => String(n).padStart(2, "0"); let iso;
  if (m[1]) iso = `${m[1]}-${p(m[2])}-${p(m[3])}`; else { const k = MON.indexOf(m[4].slice(0, 3).toLowerCase()); if (k < 0) return {}; iso = `${m[6]}-${p(k + 1)}-${p(m[5])}`; }
  const t = /(\d{1,2}[:h]\d\d ?(?:[ap]\.?m\.?)?|\d{1,2} ?[ap]\.?m\.?)[^A-Z]{0,4}([A-Z]{3,4})?/i.exec(m[7] || "");
  return { closing: iso + (t ? " " + t[0].trim() : "") };
}
// Drop pages that repeat across files, so the same specification is not read twice.
export function uniquePages(files) {
  const seen = new Set(), out = []; let skipped = 0;
  for (const f of files) for (const p of f.pages) { const k = p.text.replace(/\W+/g, "").toLowerCase(); if (k.length < 40) continue; if (seen.has(k)) { skipped++; continue; } seen.add(k); out.push({ f, p: p.p, text: p.text }); }
  return { pages: out, skipped };
}
// Pages that say nothing about the work: contents lists and pure French duplicates.
export const worthReading = t => !/table of contents/i.test(t.slice(0, 200)) && !((t.match(/\b(le|la|les|des|une|dans|pour|avec|sont|être)\b/gi) || []).length > (t.match(/\b(the|and|of|to|for|with|shall|be)\b/gi) || []).length * 1.5);
export const scaleOf = t => { const m = [...new Set([...t.matchAll(/\b1\s?:\s?(\d{1,4})\b/g)].map(x => +x[1]).filter(x => x >= 5 && x <= 5000))]; return m.length === 1 ? m[0] : null; };
export const metresPerPoint = scale => scale * 0.0254 / 72;
export const SHEET = /^(G|C|S|A|M|P|E|L|FP|ID|AD|SD|MD|ED|I)-?\d{1,3}(\.\d{1,2})?$/;
// The sheet number sits alone on a line in the title block. Post and panel tags such as P2 do not decide it.
export const sheetNo = t => {
  const most = xs => { const c = new Map(); xs.forEach(x => c.set(x, (c.get(x) || 0) + 1)); return [...c].sort((a, b) => b[1] - a[1])[0]?.[0] || ""; };
  const alone = t.split("\n").map(x => x.trim()).filter(x => SHEET.test(x)), dotted = alone.filter(x => /[.-]|\d{3}/.test(x)); if (dotted.length) return most(dotted);
  const all = [...t.matchAll(/\b([A-Z]{1,2}-?\d{1,3}(?:\.\d{1,2})?)\b/g)].map(x => x[1]).filter(x => SHEET.test(x)); return alone.length ? alone.at(-1) : all.length && all.length < 12 ? all.at(-1) : "";
};

// The client's price form, found by its headings. Returns null when unsure.
export function parseForm(wb) {
  const val = c => { const v = c.value; if (v === null || v === undefined) return ""; if (typeof v === "object") return v.richText ? v.richText.map(r => r.text).join("") : v.formula || v.sharedFormula ? "=" : String(v.text ?? v.result ?? ""); return String(v); };
  const isF = c => !!(c.value && typeof c.value === "object" && (c.value.formula || c.value.sharedFormula));
  let best = null;
  wb.eachSheet(ws => {
    let H = null;
    ws.eachRow((r, n) => {
      if (H) return; const t = []; r.eachCell({ includeEmpty: false }, (c, k) => { if (!c.isMerged || c.master === c) t[k] = val(c).toLowerCase().replace(/\s+/g, " ").trim(); });
      const f = (...re) => { for (const x of re) { const i = t.findIndex(v => v && v.length < 90 && x.test(v)); if (i > 0) return i; } return 0; };
      const h = { n, no: f(/^item/, /^(no|#|ref)\b\.?/), unit: f(/unit of measure|^uom$|^units?$/), qty: f(/quantity|^qty/), price: f(/price per unit|unit price|unit rate|unit cost|^rate/), desc: f(/description|class of labour|^work|^item description/) };
      if (h.unit && h.qty && h.price && h.desc && new Set([h.unit, h.qty, h.price, h.desc]).size === 4) H = h;
    });
    if (!H) return; const items = []; let head = "", lump = null, company = null;
    ws.eachRow((r, n) => {
      r.eachCell({ includeEmpty: false }, (c, k) => {
        if (c.isMerged && c.master !== c) return; const s = val(c); if (s.length > 90) return;
        const right = () => { for (let j = k + 1; j < k + 14; j++) { const x = r.getCell(j); if (x.isMerged && x.master === c) continue; return !isF(x) && ["", "$"].includes(val(x).trim()) ? x.address : null; } };
        if (!lump && /lump sum amount|total lump sum/i.test(s)) lump = right(); if (!company && /^(company|bidder|contractor)('s)?( legal)? name/i.test(s.trim())) company = right();
      });
      if (n <= H.n) return; const desc = val(r.getCell(H.desc)).trim(), unit = val(r.getCell(H.unit)).trim(), qty = num(val(r.getCell(H.qty))), pc = r.getCell(H.price); let no = H.no ? val(r.getCell(H.no)).trim() : String(items.length + 1);
      if (/^total/i.test(desc)) { head = ""; return; }
      if (desc && !unit && qty === null) { head = no ? desc : head; return; }
      if (!desc || !unit || qty === null || isF(pc)) return;
      const sub = /^[ivx]+\)|^[a-z]\)/i.test(desc) || (head && desc.toLowerCase().startsWith(head.split(/[\s(]/)[0].toLowerCase())) || /surface/i.test(head) && /floor/i.test(desc);
      items.push({ no: no || String(items.length + 1), desc: sub ? `${desc}. ${head}` : desc, unit, qty, price_cell: pc.address, spec: H.no + 1 < H.desc ? val(r.getCell(H.no + 1)).trim() : "" });
    });
    if (items.length && new Set(items.map(i => i.no)).size === items.length && (!best || items.length > best.items.length)) best = { sheet: ws.name, lump_sum_cell: lump, lump_sum: !!lump, company_cell: company, items };
  });
  return best;
}
// A form line with a specification number becomes a work item without asking Claude.
const UNITS = { "m": "M", "lm": "M", "l.m.": "M", "m²": "SM", "m2": "SM", "sq.m": "SM", "sm": "SM", "m³": "CM", "m3": "CM", "cm": "CM", "units": "EA", "unit": "EA", "each": "EA", "ea": "EA", "no": "EA", "lump sum": "LS", "ls": "LS", "kg": "KG", "tonne": "T", "t": "T", "hr": "HR", "hour": "HR", "day": "DAY" };
export const unitOf = u => UNITS[String(u || "").toLowerCase().trim()] || String(u || "EA").toUpperCase().slice(0, 10);
const waste = s => /remov|demol|cut|clean|connect|grout|dispos/i.test(s) ? 0 : /concrete/i.test(s) ? .05 : /pipe|tile|floor|drywall|duct/i.test(s) ? .1 : 0;
export function formItems(form, DIV) {
  return form.items.map(x => { const d = +(/^(\d\d)\b/.exec(x.spec || "")?.[1] || 0); return DIV[d] ? { div: d, csi: x.spec.slice(0, 20), section: "", desc: x.desc.slice(0, 300), unit: unitOf(x.unit), ref: "Client price form", client_item: x.no, measures_client_qty: true, wastage: waste(x.desc.split(". ")[0]) } : null; }).filter(Boolean);
}
// Rate matching by words, sizes and units.
const CONV = { "SF>SM": 10.7639, "LF>M": 3.28084, "FT>M": 3.28084, "CF>CM": 35.3147, "CY>CM": 1.30795, "LB>KG": 2.20462 };
const STOP = new Set("and the of for with to in on a new existing supply install installation mm all match including".split(" "));
const words = s => new Set(String(s).toLowerCase().replace(/[^a-z0-9.]+/g, " ").split(" ").map(w => w.replace(/(ing|ed|s|al)$/, "")).filter(w => w.length > 1 && !STOP.has(w)));
const sizes = s => new Set([...String(s).matchAll(/\b(\d+(?:\.\d+)?)\s*(?:mm|x|kw|kva|a\b|mpa|m\b|gauge|ga)/gi)].map(m => m[1]));
export function matchLocal(item, rates) {
  const lead = String(item.desc).split(". ")[0], a = words(lead), sa = sizes(lead), u = unitOf(item.unit), out = [];
  for (const r of rates) {
    const ru = unitOf(r.unit), conv = ru === u ? 1 : CONV[`${ru}>${u}`]; if (!conv) continue;
    const b = words(r.desc), sb = sizes(r.desc); let hit = 0; a.forEach(w => b.has(w) && hit++); let score = 2 * hit / (a.size + b.size || 1);
    if (sa.size && sb.size && ![...sa].some(x => sb.has(x))) score *= .4;
    if (/remov|demol/i.test(lead) !== /remov|demol/i.test(r.desc)) score *= .2;
    if (score > .3) out.push({ rate: r, conv, score });
  }
  return out.sort((x, y) => y.score - x.score).slice(0, 5);
}
export const rateToPrices = (r, conv) => { const base = { basis: r.basis || "Past estimate", unit: r.unit, conv, fx: 1, index: 1, location: 1, source: r.source || "Own rates", date: r.date || "", url: "", note: r.note || "" }; return [r.lab > 0 && { ...base, price: r.lab, covers: "labour", labour_share: null }, r.mat > 0 && { ...base, price: r.mat, covers: "material", labour_share: null }].filter(Boolean); };
// Best passages for a question, by keyword.
export function passages(q, files, max = 60000) {
  const w = [...words(q)], all = files.flatMap(f => f.pages.map(p => ({ f, p, s: w.reduce((n, x) => n + Math.min(4, p.text.toLowerCase().split(x).length - 1), 0) * (f.kind === "amendment" ? 1.6 : 1) * (f.status === "superseded" ? .2 : 1) }))).filter(x => x.s > 0).sort((a, b) => b.s - a.s);
  let out = "", n = 0; for (const x of all) { const t = `[${x.f.name}, page ${x.p.p}${x.f.status === "superseded" ? ", SUPERSEDED" : ""}]\n${x.p.text.slice(0, 6000)}\n\n`; if (out.length + t.length > max) break; out += t; n++; } return { text: out || "None found.", n };
}

// ---- Your own takeoff or BOQ files, read by their headings ----
export function gridOf(text, csv) {
  if (csv) { const rows = []; let row = [], cur = "", q = false; for (let i = 0; i < text.length; i++) { const c = text[i]; if (q) { if (c === '"') { if (text[i + 1] === '"') { cur += '"'; i++; } else q = false; } else cur += c; } else if (c === '"') q = true; else if (c === ",") { row.push(cur); cur = ""; } else if (c === "\n") { row.push(cur.replace(/\r$/, "")); rows.push(row); row = []; cur = ""; } else cur += c; } row.push(cur); rows.push(row); return [{ sheet: "", rows }]; }
  const sheets = {}; for (const l of text.split("\n")) { const m = /^(.+)!([A-Z]{1,3})(\d+) = (.*)$/.exec(l); if (!m) continue; const col = [...m[2]].reduce((a, c) => a * 26 + c.charCodeAt(0) - 64, 0) - 1; let v = m[4]; const f = /^=.* \[(.*)\]$/.exec(v); if (f) v = f[1]; ((sheets[m[1]] ||= [])[+m[3] - 1] ||= [])[col] = v; }
  return Object.entries(sheets).map(([sheet, rows]) => ({ sheet, rows: Array.from(rows, r => Array.from(r || [], v => v ?? "")) }));
}
const DIVWORDS = [[3, /grade beam|concrete|rebar|reinforc|footing|\bgrout|formwork/i], [31, /excavat|backfill|regrad|earthwork|trench/i], [26, /heat trac|conduit|electric|lighting|panel|wiring|breaker/i], [7, /eavestrough|downspout|flashing|membrane|roofing|insulation|sealant|\bsbs\b|vapou?r/i], [5, /structural steel|moment frame|steel (beam|column|frame|plate)|knife plate|clevis|bracing rod|\bw\d{3}x|\bc\d{3}x|tie-?down|hold-?down/i], [2, /demoli|remov|abate|asbestos|dispos|shoring|hazard/i], [6, /plywood|stud|lumber|timber|\blog|sill plate|joist|sheathing|blocking|strapping|post|nailer|framing|screw|simpson|anchor|clip|bolt|borate|wood|chinking|pwf|nail/i], [9, /drywall|gypsum|paint|tile|floor finish|ceiling/i], [8, /door|window|glaz|hardware set/i], [21, /sprinkler/i], [22, /plumb|drain|pipe|fixture|sewer/i], [23, /duct|hvac|diffuser|boiler|furnace/i], [28, /fire alarm|security/i], [32, /paving|landscap|fence|asphalt/i], [1, /supervis|mobili[sz]|permit|bond|trailer|cleanup|scaffold/i]];
const divOf = s => DIVWORDS.find(d => d[1].test(s))?.[0];
export const guessDiv = (...xs) => { for (const x of xs) { const d = x && divOf(x); if (d) return d; } return 6; };
export function parseQty(v) {
  const s = String(v ?? "").replace(/,(?=\d{3})/g, "").trim(); if (!s) return { qty: null, note: "" }; if (/^[~≈]?\s*\d+(\.\d+)?$/.test(s)) return { qty: +s.replace(/[~≈\s]/g, ""), note: /^[~≈]/.test(s) ? "Approximate in your file" : "" };
  if (/^lot$|^l\.?s\.?$/i.test(s)) return { qty: 1, note: "", lot: true }; const m = /^[~≈]?\s*(\d+(?:\.\d+)?)/.exec(s); return m ? { qty: +m[1], note: `Your file says "${s}"` } : { qty: null, note: `Your file says "${s}"` };
}
export function importTakeoff(grids, file) {
  const items = [], notes = [], seen = new Set();
  for (const { rows } of grids) {
    let H = null, sec = "";
    for (const r of rows) {
      const t = r.map(x => String(x ?? "").toLowerCase().replace(/\s+/g, " ").trim()), f = (...re) => { for (const x of re) { const i = t.findIndex(v => v && v.length < 60 && x.test(v)); if (i >= 0) return i; } return -1; };
      const h = { desc: f(/^description/, /description|^work/), item: f(/^item( name)?$/, /^material$/), unit: f(/^(unit|uom|units|unit of meas.*)$/), qty: f(/^(qty|quantity)\.?$/, /^(total |net )?(qty|quantity)/), sec: f(/^section$|^division$|^category$|^trade$/), ref: f(/\bref/, /drawing|sheet/), note: f(/^notes?$|remark|comment/), basis: f(/^basis$|status|confidence/), lab: f(/unit.*lab/), mat: f(/unit.*mat/), all: f(/^unit (cost|price|rate)/, /^rate$/) };
      if (h.qty >= 0 && h.unit >= 0 && (h.desc >= 0 || h.item >= 0)) { H = h; continue; } if (!H) continue;
      const g = k => H[k] >= 0 ? String(r[H[k]] ?? "").trim() : "", name = /^\d*$/.test(g("item")) ? "" : g("item"), d = g("desc"), full = [name, d].filter(Boolean).join(": "), s = g("sec") || sec;
      if (!full) { const one = r.map(x => String(x ?? "").trim()).filter(Boolean); if (one.length === 1) sec = one[0]; continue; }
      if (!g("unit") && !g("qty")) { sec = full.slice(0, 80); continue; }
      if (/flag|verify|note/i.test(s) || /^[-–]$/.test(g("unit"))) { notes.push([full, g("note")].filter(Boolean).join(". ")); continue; }
      if (/\b(sub)?total\b/i.test(name || d)) { notes.push([full, g("qty") && `Your file totals ${g("qty")} ${g("unit")}`, g("note")].filter(Boolean).join(". ")); continue; }
      const key = full.toLowerCase().replace(/\W+/g, "") + g("qty"); if (seen.has(key)) continue; seen.add(key);
      const q = parseQty(g("qty")), unit = q.lot || /^lot$/i.test(g("unit")) ? "LS" : unitOf(g("unit")), all = num(g("all").replace(/[$,]/g, "")), lab = num(g("lab").replace(/[$,]/g, "")), mat = num(g("mat").replace(/[$,]/g, ""));
      const pr = (p, covers) => ({ basis: "Past estimate", price: p, unit, conv: 1, fx: 1, index: 1, location: 1, covers, labour_share: covers === "installed" ? .37 : null, source: file, url: "", date: "", note: "" });
      items.push({ div: guessDiv(name, d.split(/ c\/w | into | to concrete/)[0], full, s), csi: "", section: s.slice(0, 80), desc: full.slice(0, 300), unit: unit === "LM" ? "M" : unit, qty: unit === "LS" && q.qty === null ? 1 : q.qty, qty_basis: `Your takeoff file${g("basis") ? `, ${g("basis").toLowerCase()}` : ""}`, wastage: ["M", "SM", "CM"].includes(unit) ? .1 : 0, ref: g("ref").slice(0, 120), note: [g("note"), q.note].filter(Boolean).join(". ").slice(0, 500), takeoff: [], prices: lab || mat ? [lab && pr(lab, "labour"), mat && pr(mat, "material")].filter(Boolean) : all ? [pr(all, "installed")] : [], origin: "takeoff file" });
    }
  }
  return { items, notes };
}
// A sheet with no words about new work only shows what is already there.
export const sheetIsNew = t => t.length < 200 || (t.match(/\b(upgrade|new|proposed|replace\w*|remove\w*|demoli\w*|install\w*|supply|provide|repair)\b/gi) || []).length >= 2;
export const viewScales = t => [...new Set([...t.matchAll(/\b1\s?:\s?(\d{1,4})\b/g)].map(x => +x[1]).filter(x => x >= 1 && x <= 5000))];
