import assert from "node:assert/strict"; import test from "node:test";
import { calcItem, fitsUnit, rowQty, totals } from "../src/engine/calc.js";
import { classify, gridOf, importTakeoff, metresPerPoint, sheetNo } from "../src/engine/local.js";

const t = { wages: [{ trade: "Carpenter", rate: 80 }], markups: [{ name: "Overhead", rate: .1, base: "direct" }, { name: "Profit", rate: .1, base: "running" }], tax_rate: .05 };
const item = { id: "a", n: 1, div: 6, unit: "SM", desc: "Plywood", qty: 100, wastage: .1, takeoff: [], prices: [{ basis: "AI estimate", covers: "labour", trade: "Carpenter", hours: .5, unit: "SM" }, { basis: "Supplier", covers: "material", price: 20, unit: "SM", conv: 1, fx: 1, index: 1, location: 1 }] };

test("labour hours, material and wastage make the item total", () => { const x = calcItem(item, t); assert.equal(x.unit, 60); assert.ok(Math.abs(x.total - 6600) < 1e-6); assert.equal(x.status, "ai"); });
test("markups apply in order, then tax", () => { const T = totals(t, [item]); assert.ok(Math.abs(T.pre - 6600 * 1.1 * 1.1) < .01); assert.ok(Math.abs(T.all - T.pre * 1.05) < .01); });
test("deductions subtract and units are guarded", () => { assert.equal(rowQty({ length: 10, height: 3, deduct: true }), -30); assert.ok(!fitsUnit({ length: 3, width: 4 }, "M")); assert.equal(fitsUnit({ length: 12 }, "M"), true); });
test("a printed 1:100 scale converts page points to metres", () => assert.ok(Math.abs(72 * metresPerPoint(100) - 2.54) < 1e-9));
test("the sheet number comes from the title block, not from tags", () => assert.equal(sheetNo("P1\nP2 on plan\nS2.4\nFOUNDATION PLAN"), "S2.4"));
test("file names are sorted into types", () => { assert.equal(classify("Amendment No. 2.pdf", []).kind, "amendment"); assert.equal(classify("Material Takeoff.xlsx", []).kind, "takeoff"); });
test("a contractor's takeoff is imported", () => {
  const csv = "Item,Description,Qty,Unit,Source\nWOOD,,,,\n1,Plywood 12mm SW2,69.9,m2,S2.5\n2,Studs 38x140,14,ea,S2.5\n3,Sill plate,24,m,S2.7\n"; const r = importTakeoff(gridOf(csv, true), "takeoff.csv");
  assert.equal(r.items.length, 3); assert.equal(r.items[0].qty, 69.9); assert.equal(r.items[0].unit, "SM");
});
