// Estimating arithmetic. No page, storage or AI code here, so it can be tested alone.
export const DIV = {1:"General requirements",2:"Existing conditions",3:"Concrete",4:"Masonry",5:"Metals",6:"Wood, plastics and composites",7:"Thermal and moisture protection",8:"Openings",9:"Finishes",10:"Specialties",11:"Equipment",12:"Furnishings",13:"Special construction",14:"Conveying equipment",21:"Fire suppression",22:"Plumbing",23:"HVAC",25:"Integrated automation",26:"Electrical",27:"Communications",28:"Electronic safety and security",31:"Earthwork",32:"Exterior improvements",33:"Utilities",34:"Transportation",35:"Waterway and marine",40:"Process interconnections",41:"Material handling equipment",46:"Water and wastewater equipment"};
export const BASES = ["Own rate","Past estimate","Quote","Published","Web","AI estimate","Allowance"];
export const COVERS = [["installed","Labour and material"],["labour","Labour only"],["material","Material only"],["equipment","Equipment only"]];
export const STATUS = { priced: "Priced", ai: "AI estimate", allowance: "Allowance", unpriced: "No price" };
export const num = v => (v === "" || v === null || v === undefined || typeof v === "boolean" || !Number.isFinite(Number(v))) ? null : Number(v);
const DIMS = ["count","length","width","height","factor"];

export function rowQty(r) {
  const f = DIMS.map(k => num(r[k])).filter(v => v !== null);
  return f.length ? (r.deduct ? -1 : 1) * f.reduce((a, b) => a * b, 1) : 0;
}
// Does a takeoff row's shape fit the unit? One dimension for M, two for SM, three for CM.
export function fitsUnit(r, unit) {
  const need = { M: 1, SM: 2, CM: 3, EA: 0 }[unit]; if (need === undefined || r.typed) return true;
  const n = ["length","width","height"].filter(k => num(r[k]) !== null).length + (r.geom?.t === "area" ? 2 : 0);
  if (!n && num(r.factor) !== null && !r.geom) return true;
  return n === need || (r.geom && n === need + 1 && num(r.height) !== null);
}
export const itemQty = it => it.takeoff?.length ? it.takeoff.reduce((s, r) => s + rowQty(r), 0) : num(it.qty) ?? 0;
export const wageOf = (trade, t) => { const w = t?.wages || [], k = String(trade || "").toLowerCase(); return num((w.find(x => x.trade.toLowerCase() === k) || w.find(x => /labour/i.test(x.trade)) || w[0])?.rate); };
// A labour row built from hours follows the wage table; every other row is a typed price.
export const basePrice = (p, t) => num(p.hours) !== null ? num(p.hours) * (wageOf(p.trade, t) ?? 0) : num(p.price) ?? 0;
export const adjusted = (p, t) => basePrice(p, t) * (num(p.conv) ?? 1) * (num(p.fx) ?? 1) * (num(p.index) ?? 1) * (num(p.location) ?? 1);
export const labShare = p => p.covers === "labour" ? 1 : p.covers === "installed" ? num(p.labour_share) ?? 0 : 0;
const real = p => num(p.price) !== null || num(p.hours) !== null;

export function calcItem(it, t) {
  const qty = itemQty(it), waste = num(it.wastage) ?? 0, gross = qty * (1 + waste);
  let lab = 0, mat = 0, eq = 0, hours = 0;
  for (const p of it.prices || []) { const a = adjusted(p, t); if (p.covers === "equipment") eq += a; else { const s = labShare(p); lab += a * s; mat += a * (1 - s); } hours += num(p.hours) ?? 0; }
  const ps = (it.prices || []).filter(real), status = !ps.length ? "unpriced" : ps.some(p => p.basis === "Allowance") ? "allowance" : ps.some(p => p.basis === "AI estimate") ? "ai" : "priced";
  // As in the contractor's own sheets, unit costs apply to the quantity with wastage.
  const labTotal = gross * lab, matTotal = gross * mat, eqTotal = gross * eq;
  return { qty, waste, gross, lab, mat, eq, hours: hours * gross, unit: lab + mat + eq, labTotal, matTotal, eqTotal, total: labTotal + matTotal + eqTotal, status, low: num(it.low) ?? (status === "priced" ? .95 : .8), high: num(it.high) ?? (status === "priced" ? 1.1 : 1.35) };
}
export function totals(t, items) {
  const c = new Map(items.map(i => [i.id, calcItem(i, t)])), divs = new Map(), trades = new Map(), by = { priced: 0, ai: 0, allowance: 0, unpriced: 0 };
  let direct = 0, low = 0, high = 0, lab = 0, mat = 0, eq = 0;
  for (const i of items) {
    const x = c.get(i.id); direct += x.total; low += x.total * x.low; high += x.total * x.high; lab += x.labTotal; mat += x.matTotal; eq += x.eqTotal; by[x.status] += x.total;
    const d = divs.get(i.div) || { div: i.div, total: 0, items: 0 }; d.total += x.total; d.items++; divs.set(i.div, d);
    for (const p of i.prices || []) if (num(p.hours) !== null) { const k = p.trade || "Labourer", h = trades.get(k) || { trade: k, hours: 0, cost: 0 }; h.hours += p.hours * x.gross; h.cost += adjusted(p, t) * x.gross; trades.set(k, h); }
  }
  let run = direct; const markups = (t.markups || []).map(m => { const amount = (num(m.rate) ?? 0) * (m.base === "running" ? run : direct); run += amount; return { ...m, amount }; });
  const tax = run * (num(t.tax_rate) ?? 0), k = direct ? run / direct : 1;
  return { c, direct, lab, mat, eq, by, markups, pre: run, tax, all: run + tax, low: low * k, high: high * k, trades: [...trades.values()].sort((a, b) => b.cost - a.cost), divs: [...divs.values()].sort((a, b) => a.div - b.div) };
}
const cents = v => Math.round((v + Number.EPSILON) * 100) / 100;
export function clientForm(t, items, T) {
  const cf = t.client_form; if (!cf?.items?.length) return null;
  const k = T.direct ? T.pre / T.direct : 0, nos = new Set(cf.items.map(x => String(x.no)));
  const rows = cf.items.map(f => {
    const mine = items.filter(i => String(i.client_item ?? "") === String(f.no)), mq = mine.filter(i => i.measures_client_qty);
    const direct = mine.reduce((s, i) => s + T.c.get(i.id).total, 0), ours = mq.length ? mq.reduce((s, i) => s + T.c.get(i.id).qty, 0) : null;
    const q = num(f.qty) ?? 0, per = ours || q, unit = per ? cents(direct / per * k) : 0;
    return { ...f, qty: q, ours, diff: ours > 0 && q ? ours / q - 1 : null, direct, unit_price: unit, ext: cents(unit * q), mine };
  });
  const rest = items.filter(i => !nos.has(String(i.client_item ?? ""))), restDirect = rest.reduce((s, i) => s + T.c.get(i.id).total, 0), lump = cf.lump_sum ? cents(restDirect * k) : null;
  return { rows, rest, restDirect, lump, total: cents(rows.reduce((s, r) => s + r.ext, 0) + (lump || 0)) };
}
// "stop" checks keep the estimate marked as a draft; the others are for information.
export function checks(t, items, files, T, F) {
  const out = [], add = (key, n, text, stop, go) => { if (n) out.push({ key, n, text, stop, go }); };
  const C = i => T.c.get(i.id), dead = new Set(files.filter(f => f.status === "superseded").map(f => f.id)), s = n => n === 1 ? "" : "s", are = n => n === 1 ? "is" : "are";
  add("empty", items.length ? 0 : 1, "The estimate has no items yet", true, "package");
  let n = items.filter(i => C(i).status === "unpriced").length; add("unpriced", n, `${n} item${s(n)} ${n === 1 ? "has" : "have"} no price`, true, "estimate");
  n = items.filter(i => C(i).qty <= 0).length; add("noqty", n, `${n} item${s(n)} ${n === 1 ? "has" : "have"} no quantity`, true, "estimate");
  n = items.filter(i => i.checked === false).length; add("unchecked", n, `${n} item${s(n)} ${are(n)} not checked by you yet`, true, "estimate");
  n = (t.markups || []).filter(m => num(m.rate) === null).length; add("markups", n, `${n} markup${s(n)} ${are(n)} not set`, true, "estimate");
  n = items.filter(i => (i.takeoff || []).some(r => dead.has(r.src?.f))).length; add("superseded", n, `${n} item${s(n)} measured from a superseded drawing`, true, "estimate");
  if (T.direct) { const p = Math.round(100 * T.by.ai / T.direct); add("ai", p, `${p}% of direct cost is AI estimates. Replace the largest with quotes or your rates`, false, "estimate"); const a = Math.round(100 * T.by.allowance / T.direct); add("allow", a, `${a}% of direct cost is allowances`, false, "estimate"); }
  n = items.filter(i => /allowance|assum/i.test(i.qty_basis || "") && !i.takeoff?.length && i.unit !== "LS").length; add("qallow", n, `${n} quantit${n === 1 ? "y is an assumption" : "ies are assumptions"}, not measured`, false, "estimate");
  n = items.filter(i => (i.takeoff || []).some(r => !fitsUnit(r, i.unit))).length; add("units", n, `${n} item${s(n)} where the measurements don't fit the unit`, false, "estimate");
  if (F) {
    n = F.rows.filter(r => r.direct <= 0).length; add("formempty", n, `${n} client form item${s(n)} with no cost behind ${n === 1 ? "it" : "them"}`, true, "form");
    n = F.rows.filter(r => r.diff !== null && Math.abs(r.diff) > .05).length; add("formqty", n, `${n} form quantit${n === 1 ? "y differs" : "ies differ"} from the takeoff by more than 5%`, false, "form");
    add("formrest", F.lump === null ? F.rest.length : 0, `${F.rest.length} item${s(F.rest.length)} not placed on the client form`, true, "form");
  }
  add("tax", num(t.tax_rate) === null ? 1 : 0, "Tax rate not set", false, "estimate");
  n = (t.review || []).filter(r => !r.done).length; add("review", n, `${n} review point${s(n)} to look at`, false, "review");
  n = (t.submission || []).filter(x => !x.done).length; add("submission", n, `${n} submission document${s(n)} still to do`, false, "details");
  return out;
}
export function daysLeft(iso, now = new Date()) {
  const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(iso || ""); if (!m) return null;
  return Math.round((Date.UTC(+m[1], m[2] - 1, +m[3]) - Date.UTC(now.getFullYear(), now.getMonth(), now.getDate())) / 864e5);
}
