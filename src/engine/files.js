// Opening PDFs and Excel files in the browser.
import { platform } from "../platform/index.js";
import { num } from "./calc.js";
import { SHEET } from "./local.js";
import workerUrl from "../pdf.worker.js?url";
let pdfjs; const open = new Map(), raw = new Map();
const lib = async () => { if (!pdfjs) { pdfjs = await import("pdfjs-dist"); pdfjs.GlobalWorkerOptions.workerSrc = workerUrl; } return pdfjs; };
export const excel = async () => { const m = await import("exceljs/dist/exceljs.min.js"); return m.default || window.ExcelJS || m; };
export const remember = (id, bytes) => raw.set(id, bytes);
export async function bytesOf(f) { if (raw.has(f.id)) return raw.get(f.id); if (!f.asset) throw { message: `${f.name} was only open for that visit. Add it again to view it.` }; const b = await platform.fileBytes(f.asset); raw.set(f.id, b); return b; }
export function pdfOf(f) {
  if (!open.has(f.id)) { const p = (async () => { const L = await lib(), data = (await bytesOf(f)).slice(); return L.getDocument({ data, isEvalSupported: false }).promise; })(); open.set(f.id, p); p.catch(() => open.delete(f.id)); }
  return open.get(f.id);
}
export async function pageText(doc, n) {
  const pg = await doc.getPage(n), c = await pg.getTextContent(); let out = "", y = null;
  for (const i of c.items) { if (y !== null && Math.abs(i.transform[5] - y) > 3) out += "\n"; else if (out && !out.endsWith(" ")) out += " "; out += i.str; y = i.transform[5]; }
  return out.replace(/[ \t]+/g, " ").replace(/\n\s*\n+/g, "\n").trim();
}
// On a drawing, the sheet number is the largest text that looks like one, nearest the lower right corner.
async function titleNo(pg, v) {
  let best = null; for (const it of (await pg.getTextContent()).items) { const s = (it.str || "").trim(); if (!SHEET.test(s)) continue; const size = Math.hypot(it.transform[2], it.transform[3]), [x, y] = v.convertToViewportPoint(it.transform[4], it.transform[5]), at = x / v.width + y / v.height; if (!best || size > best.size * 1.05 || (size > best.size * .95 && at > best.at)) best = { s, size, at }; }
  return best?.s || "";
}
export async function readPdf(f, onPage) {
  const doc = await pdfOf(f), pages = [];
  for (let i = 1; i <= doc.numPages; i++) { onPage?.(i, doc.numPages); const pg = await doc.getPage(i), v = pg.getViewport({ scale: 1 }); const big = Math.max(v.width, v.height) > 1100; pages.push({ p: i, text: await pageText(doc, i), big, ...(big ? { no: await titleNo(pg, v) } : {}) }); pg.cleanup(); }
  return pages;
}
const cellText = v => { if (v === null || v === undefined) return ""; if (v instanceof Date) return v.toISOString().slice(0, 10); if (typeof v === "object") { if (v.formula || v.sharedFormula) return "=" + (v.formula || "shared formula") + (v.result !== undefined && typeof v.result !== "object" ? ` [${v.result}]` : ""); if (v.richText) return v.richText.map(r => r.text).join(""); return String(v.text ?? v.result ?? ""); } return String(v); };
const plain = v => v && typeof v === "object" && !(v instanceof Date) ? (v.richText ? v.richText.map(r => r.text).join("") : v.result ?? v.text ?? null) : v;
export async function book(bytes) { const X = await excel(), wb = new X.Workbook(); await wb.xlsx.load(bytes.slice().buffer); return wb; }
export async function readXlsx(f) {
  const wb = await book(await bytesOf(f)), out = [];
  wb.eachSheet(ws => ws.eachRow({ includeEmpty: false }, r => r.eachCell({ includeEmpty: false }, c => { if (c.isMerged && c.master !== c) return; const t = cellText(c.value).trim(); if (t) out.push(`${ws.name}!${c.address} = ${t.replace(/\s+/g, " ").slice(0, 400)}`); })));
  return out.join("\n");
}
// Rates from a price list or a past estimate: finds the header row by its words.
export async function readRates(name, bytes) {
  let rows = [];
  if (/\.csv$/i.test(name)) rows = new TextDecoder().decode(bytes).split(/\r?\n/).map(l => [...l.matchAll(/("([^"]|"")*"|[^,]*)(,|$)/g)].map(m => m[1].replace(/^"|"$/g, "").replace(/""/g, '"')));
  else { const wb = await book(bytes); wb.eachSheet(ws => { ws.eachRow({ includeEmpty: true }, r => { const a = []; for (let c = 1; c <= Math.min(ws.columnCount, 40); c++) a.push(plain(r.getCell(c).value)); rows.push(a); }); }); }
  const T = v => String(v ?? "").toLowerCase().replace(/\s+/g, " ").trim(), out = []; let h = null, div = null, date = "";
  for (const r of rows) {
    const t = r.map(T);
    const d = t.findIndex(x => /^(date:?)$/.test(x)); if (d >= 0 && r[d + 1]) { const v = r[d + 1]; date = v instanceof Date ? v.toISOString().slice(0, 10) : String(v); }
    if (t.some(x => /^(item )?description$|^desc\.?$|^work$/.test(x)) && t.some(x => /unit|rate|price|cost/.test(x))) {
      const f = re => t.findIndex(x => re.test(x));
      h = { desc: f(/description|^desc|^work$/), unit: f(/^(unit|uom|unit of measure(ment)?)$/), lab: f(/unit.*lab|labou?r.*(rate|unit)/), mat: f(/unit.*mat|material.*(rate|unit)/), all: f(/unit cost|unit price|unit rate|^rate$|^price$/), csi: f(/csi|spec|section/) }; continue;
    }
    if (!h) continue;
    const m = /^div\.? ?0?(\d+)/.exec(t[h.csi] || t[1] || ""); if (m) { div = +m[1]; continue; }
    const desc = String(r[h.desc] ?? "").trim(), unit = String(r[h.unit] ?? "").trim().toUpperCase(); if (!desc || !unit) continue;
    let lab = num(h.lab >= 0 ? r[h.lab] : null) || 0, mat = num(h.mat >= 0 ? r[h.mat] : null) || 0; const all = num(h.all >= 0 ? r[h.all] : null) || 0;
    let note = ""; if (all && lab + mat < all * .98) { note = lab || mat ? "Labour and material did not add up to the unit cost in the file, so the unit cost was used" : ""; const s = lab ? lab / all : .37; lab = all * s; mat = all - lab; }
    if (lab + mat <= 0) continue;
    out.push({ desc: desc.slice(0, 300), unit: unit.slice(0, 10), div, lab: +lab.toFixed(4), mat: +mat.toFixed(4), date, source: name.slice(0, 120), note });
  }
  return out;
}
// Drawing sheet as pictures for the AI: the whole sheet, then enlarged parts.
export async function sheetImages(f, page, max) {
  const doc = await pdfOf(f), pg = await doc.getPage(page), v1 = pg.getViewport({ scale: 1 });
  const shot = async (nx, ny, ix, iy, long) => {
    const w = v1.width / nx, h = v1.height / ny, over = nx > 1 || ny > 1 ? .06 : 0, s = long / Math.max(w, h), c = document.createElement("canvas");
    c.width = Math.round(w * s * (1 + 2 * over)); c.height = Math.round(h * s * (1 + 2 * over)); const x = c.getContext("2d"); x.fillStyle = "#fff"; x.fillRect(0, 0, c.width, c.height);
    await pg.render({ canvasContext: x, viewport: pg.getViewport({ scale: s, offsetX: -(ix - over) * w * s, offsetY: -(iy - over) * h * s }) }).promise;
    const b = await new Promise(r => c.toBlob(r, "image/jpeg", .85)); c.width = c.height = 0; return b;
  };
  const images = [await shot(1, 1, 0, 0, 1568)], tiles = [], [nx, ny] = max >= 7 ? [3, 2] : max >= 5 ? [2, 2] : max >= 3 ? [2, 1] : [0, 0], n = v => Math.round(Math.min(1000, Math.max(0, v)));
  for (let y = 0; y < ny; y++) for (let x = 0; x < nx; x++) { images.push(await shot(nx, ny, x, y, 1500)); tiles.push([n((x - .06) / nx * 1000), n((y - .06) / ny * 1000), n((x + 1.06) / nx * 1000), n((y + 1.06) / ny * 1000)]); }
  pg.cleanup(); return { images, tiles };
}
