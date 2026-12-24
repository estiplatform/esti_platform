import datetime as dt
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .store import one, rows
from .verify import DIVISIONS

STATUS = {"confirmed": "Confirmed", "estimate": "Estimate", "scope": "Scope only"}


def totals(pid):
    p = one("select * from projects where id=?", pid)
    items = rows("select * from live_items where project_id=? order by division,id", pid)
    subs = {s["division"]: s for s in rows("select * from subs where project_id=?", pid)}
    k = 1 + p["escalation"]
    divs, unpriced, open_, unchecked = {}, 0, 0, 0
    for i in items:
        d = divs.setdefault(i["division"], {"division": i["division"], "name": DIVISIONS.get(i["division"], ""), "lines": 0,
                                            "labour": 0.0, "material": 0.0, "own": 0.0, "sub": None, "missing": 0})
        d["lines"] += 1
        sub = subs.get(i["division"])
        quoted = bool(sub and sub["amount"] is not None)
        unchecked += not i["reviewed"]
        if i["qty"] is None:
            open_ += not quoted
            d["missing"] += 1
        elif i["labour"] is None and i["material"] is None:
            unpriced += not quoted
            d["missing"] += 1
        else:
            q = i["qty"] * (1 + i["waste"])
            d["labour"] += q * (i["labour"] or 0) * k
            d["material"] += q * (i["material"] or 0) * k
    for code, s in subs.items():
        d = divs.setdefault(code, {"division": code, "name": DIVISIONS.get(code, ""), "lines": 0, "labour": 0.0, "material": 0.0, "own": 0.0, "sub": None, "missing": 0})
        d["sub"], d["sub_name"] = s["amount"], s["name"]
    for d in divs.values():
        d["own"] = d["labour"] + d["material"]
        d["cost"] = d["sub"] if d["sub"] is not None else d["own"]
    subtotal = sum(d["cost"] for d in divs.values())
    return {"divisions": [divs[k] for k in sorted(divs)], "subtotal": subtotal, "insurance": subtotal * p["insurance"],
            "markup": subtotal * p["markup"], "total": subtotal * (1 + p["insurance"] + p["markup"]),
            "unpriced": unpriced, "open": open_, "unchecked": unchecked, "lines": len(items)}


def workbook(pid):
    """The house estimate layout, with live formulas, plus where each quantity came from."""
    p, items = one("select * from projects where id=?", pid), rows("select * from live_items where project_id=? order by division,id", pid)
    subs = {s["division"]: s for s in rows("select * from subs where project_id=? and amount is not null", pid)}
    wb = Workbook()
    ws = wb.active
    ws.title = "Estimate"
    bold, fill, dark = Font(bold=True), PatternFill("solid", fgColor="E9ECF5"), PatternFill("solid", fgColor="14161C")

    def text(cell, v):  # tender text starting with "=" must never run as a formula
        c = ws[cell]
        c.value = str(v)
        c.data_type = "s"
        return c

    ws["A2"] = "Estimate of Materials and Cost of Construction"
    ws["A2"].font = Font(bold=True, size=14)
    ws["B4"], ws["C4"], ws["B5"] = "Date:", dt.date.today(), "Project:"
    text("C5", p["name"])
    ws["M4"], ws["N4"], ws["M5"], ws["M6"], ws["M7"] = "Summary", "Amount", "Subtotal", "Insurance, overhead and profit", "Total"
    head = ["ITEM #", "CSI SECT", "DESCRIPTION", "QTY.", "WASTAGE", "QTY WITH WASTAGE", "UNIT", "UNIT LABOR COST", "TOTAL LAB. COST",
            "UNIT MAT. COST", "TOTAL MAT. COST", "UNIT COST (LAB+MAT)", "TOTAL ITEM COST", "TRADE COST", "BASIS", "DRAWING", "HOW IT WAS WORKED OUT", "CHECKED", "RATE FROM"]
    for i, h in enumerate(head, 1):
        c = ws.cell(9, i, h)
        c.font, c.fill, c.alignment = Font(bold=True, color="FFFFFF"), dark, Alignment(wrap_text=True, vertical="center")
    r, n, k = 11, 0, 1 + p["escalation"]
    trade = []
    for d in sorted({i["division"] for i in items} | set(subs)):
        mine = [i for i in items if i["division"] == d]
        for c in range(1, len(head) + 1):
            ws.cell(r, c).fill, ws.cell(r, c).font = fill, bold
        ws[f"B{r}"], ws[f"C{r}"] = f"DIV.{d}", DIVISIONS.get(d, "").upper()
        trade.append(r)
        if d in subs:
            ws[f"N{r}"] = subs[d]["amount"]
            text(f"O{r}", f"Subcontract quote: {subs[d]['name'] or 'unnamed'}")
        else:
            ws[f"N{r}"] = f"=SUM(M{r + 1}:M{r + max(1, len(mine))})"
        r += 1
        for i in mine:
            n += 1
            ws[f"A{r}"] = n
            text(f"C{r}", i["description"])
            ws[f"D{r}"] = i["qty"] if i["qty"] is not None else "Needs input"
            ws[f"E{r}"], ws[f"G{r}"] = i["waste"], i["unit"]
            if i["qty"] is not None:
                ws[f"F{r}"] = f"=D{r}*(1+E{r})"
                if d not in subs and (i["labour"] is not None or i["material"] is not None):
                    ws[f"H{r}"], ws[f"J{r}"] = round((i["labour"] or 0) * k, 4), round((i["material"] or 0) * k, 4)
                    ws[f"I{r}"], ws[f"K{r}"] = f"=H{r}*F{r}", f"=J{r}*F{r}"
                    ws[f"L{r}"], ws[f"M{r}"] = f"=H{r}+J{r}", f"=L{r}*F{r}"
            how = "; ".join(f"{x['name']} = {x['value']:g} {x['unit']}" for x in i["inputs"])
            text(f"O{r}", STATUS[i["status"]])
            text(f"P{r}", i["ref"])
            text(f"Q{r}", ". ".join(x for x in [i["formula"], how, *i["reasons"], i["note"]] if x))
            text(f"R{r}", "Yes" if i["reviewed"] else "No")
            text(f"S{r}", i["rate_src"])
            r += 1
        r += 1
    sub = r
    ws[f"A{r}"], ws[f"N{r}"] = "SUB TOTAL", ("=" + "+".join(f"N{t}" for t in trade)) if trade else 0
    ws[f"A{r + 1}"], ws[f"L{r + 1}"], ws[f"N{r + 1}"] = "INSURANCE", p["insurance"], f"=N{sub}*L{r + 1}"
    ws[f"A{r + 2}"], ws[f"L{r + 2}"], ws[f"N{r + 2}"] = "OVERHEAD AND PROFIT", p["markup"], f"=N{sub}*L{r + 2}"
    ws[f"A{r + 3}"], ws[f"N{r + 3}"] = "TOTAL BASE BID", f"=SUM(N{sub}:N{r + 2})"
    for x in range(4):
        ws[f"A{r + x}"].font = ws[f"N{r + x}"].font = bold
    ws["N5"], ws["N6"], ws["N7"] = f"=N{sub}", f"=N{sub + 1}+N{sub + 2}", "=N5+N6"
    ws[f"L{r + 1}"].number_format = ws[f"L{r + 2}"].number_format = "0.0%"
    for row in ws.iter_rows(min_row=4, max_row=r + 3):
        for c in row:
            if c.column_letter in "HIJKMN" or (c.column_letter == "L" and c.row < sub):
                c.number_format = "#,##0.00"
            if c.column_letter == "E":
                c.number_format = "0%"
            if c.column_letter in "CQ":
                c.alignment = Alignment(wrap_text=True, vertical="top")
    for i, w in enumerate([8, 10, 58, 11, 10, 11, 7, 11, 13, 11, 13, 12, 14, 15, 13, 11, 60, 9, 34], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "D10"
    t = totals(pid)
    qs = wb.create_sheet("Open queries")
    qs.append(["Question", "Why it matters", "Drawing", "Answer"])
    for q in rows("select q.*, p.sheet from live_queries q left join pages p on p.id=q.page_id where q.project_id=?", pid):
        qs.append([None] * 4)
        for c, v in enumerate([q["question"], q["why"], q["sheet"] or "", q["answer"]], 1):
            cell = qs.cell(qs.max_row, c, str(v))
            cell.data_type = "s"
    for c, w in zip("ABCD", (70, 60, 12, 40)):
        qs.column_dimensions[c].width = w
    if t["unpriced"] or t["open"]:
        ws["C7"] = f"Not a complete price: {t['open']} lines have no quantity and {t['unpriced']} have no rate."
        ws["C7"].font = Font(bold=True, color="C02617")
    b = BytesIO()
    wb.save(b)
    return b.getvalue()


def quote_docx(pid, company, validity):
    import docx
    p, t = one("select * from projects where id=?", pid), totals(pid)
    d = docx.Document()
    d.add_heading("Quotation", 0)
    d.add_paragraph(f"Project: {p['name']}\nDate: {dt.date.today():%d %B %Y}" + (f"\nFrom: {company}" if company else "") + f"\nValid for: {validity} days")
    if t["unpriced"] or t["open"]:
        r = d.add_paragraph().add_run(f"Draft. {t['open']} lines have no quantity and {t['unpriced']} have no rate, so this total is not complete.")
        r.bold = True
    d.add_heading("Price by trade", 1)
    tb = d.add_table(1, 2, style="Light Grid Accent 1")
    tb.rows[0].cells[0].text, tb.rows[0].cells[1].text = "Trade", "Amount (CAD, taxes extra)"
    # Insurance and markup are spread across trades: a client quote does not show the margin.
    f = t["total"] / t["subtotal"] if t["subtotal"] else 1
    for x in t["divisions"]:
        if x["cost"]:
            c = tb.add_row().cells
            c[0].text, c[1].text = x["name"], f"${x['cost'] * f:,.2f}"
    c = tb.add_row().cells
    c[0].text, c[1].text = "Total", f"${t['total']:,.2f}"
    gaps = rows("select description, ref from live_items where project_id=? and qty is null and division not in (select division from subs where project_id=? and amount is not null)", pid, pid)
    if gaps:
        d.add_heading("Not included in this price", 1)
        for g in gaps:
            d.add_paragraph(g["description"] + (f" (drawing {g['ref']})" if g["ref"] else ""), style="List Bullet")
    b = BytesIO()
    d.save(b)
    return b.getvalue()
