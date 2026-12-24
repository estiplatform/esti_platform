"""Quantities that need no AI: footing sizes from a schedule, times the marks counted on the plans."""
import re

from . import extract
from .measure import quantity
from .store import db, insert, rows

MARK = re.compile(r"^([A-Z]{1,4}-?\d{1,2}[A-Z]?)$")
SIZE = re.compile(r"^(\d{3,4})\s*(?:MM)?\s*[X×]\s*(\d{3,4})\s*(?:MM)?\s*[X×]\s*(\d{2,4})\s*(?:MM)?\s*(?:DP|DEEP|THK|THICK)?\.?$", re.I)
FOOTING = re.compile(r"PAD FOOTING|SPREAD FOOTING|COLUMN FOOTING|PILE CAP|FOOTING SCHEDULE", re.I)


def footings(sheets):
    """sheets: [(page, words)]. Returns (items, conflicts). Each mark is one line: count x length x width x depth."""
    found = {}
    for page, ws in sheets:
        for n in extract.notes(ws).values():
            if n["kind"] != "schedule":
                continue
            cells = [c.strip() for c in n["text"].split("|")]
            m = MARK.match(cells[0])
            s = SIZE.match(cells[1]) if m and len(cells) > 1 else None
            if s and not re.search(r"EXIST", n["title"], re.I):
                found.setdefault(m[1], []).append({"size": tuple(int(x) for x in s.groups()), "page": page, "note": n, "titled": bool(FOOTING.search(n["title"]))})
    items, conflicts = [], []
    for mark, rows_ in sorted(found.items()):
        if not any(r["titled"] for r in rows_):  # three sizes alone could be a cabinet. A schedule title has to say footing
            continue
        if len({r["size"] for r in rows_}) > 1:
            conflicts.append((mark, rows_))
            continue
        plans = []
        for page, ws in sheets:
            if "PLAN" in (page["title"] or "").upper():
                on, listed = extract.find_tags(ws, mark)
                if on:
                    plans.append((page, on, listed))
        r = next(r for r in rows_ if r["titled"])
        (l, w, d), src = r["size"], r["page"]
        ev = [{"page_id": src["id"], "sheet": src["sheet"], "quote": r["note"]["text"][:400], "boxes": r["note"]["boxes"], "for": "item"}]
        P = lambda name, v: {"name": name, "kind": "printed", "value": v, "unit": "mm", "sheet": src["sheet"]}
        item = {"mark": mark, "description": f"Concrete pad footing {mark}, {l} x {w} x {d} mm deep", "division": "03", "unit": "CM", "source": "schedule",
                "page_id": src["id"], "ref": src["sheet"], "evidence": ev, "qty": None, "formula": "", "inputs": [], "status": "scope",
                "reasons": [f"{mark} is in the schedule, but its mark was not found on any plan"]}
        if plans:
            names, inputs = [], [P("length", l), P("width", w), P("depth", d)]
            for k, (page, on, _) in enumerate(plans, 1):
                names.append(f"count_{k}")
                inputs.append({"name": f"count_{k}", "kind": "count", "tag": mark, "value": len(on), "unit": "ea", "sheet": page["sheet"]})
                ev.append({"page_id": page["id"], "sheet": page["sheet"], "quote": mark, "boxes": on, "for": "count"})
            formula = f"({' + '.join(names)}) * length * width * depth"
            total = sum(len(on) for _, on, _ in plans)
            where = " and ".join(f"{len(on)} on {p['sheet']}" for p, on, _ in plans)
            item.update(qty=quantity(formula, {i["name"]: (i["value"], i["unit"]) for i in inputs}, "CM")["value"], formula=formula, inputs=inputs, status="estimate",
                        page_id=plans[0][0]["id"], ref=plans[0][0]["sheet"],
                        reasons=[f"{total} counted: {where}. Marks listed in schedules are left out", "Sizes have no unit printed and are read as millimetres"]
                        + (["Check that the plans do not show the same footings twice"] if len(plans) > 1 else []))
        items.append(item)
    return items, conflicts


def refresh(pid, words):
    """words(page) -> the page's words. Rebuilds these lines, but never one a person has checked."""
    pages = rows("""select * from pages where project_id=? and drawing=1 and standing='current' and src!='none'
                    and (text like '%FOOTING%' or upper(title) like '%PLAN%')""", pid)
    if not any("FOOTING" in p["text"].upper() and "SCHEDULE" in p["text"].upper() for p in pages):
        pages = []
    items, conflicts = footings([(p, words(p)) for p in pages])
    db().execute("delete from queries where project_id=? and kind='schedule' and done=0", (pid,))
    db().execute("delete from items where project_id=? and source='schedule' and reviewed=0", (pid,))
    kept = {i["description"] for i in rows("select description from items where project_id=? and source='schedule'", pid)}
    for it in items:
        it.pop("mark")
        if it["description"] not in kept:
            iid = insert("items", project_id=pid, waste=.1, **it)
            if it["qty"] is None:
                insert("queries", project_id=pid, item_id=iid, page_id=it["page_id"], kind="schedule", question=f"What is the quantity of “{it['description']}”?", why=it["reasons"][0])
    for mark, rs in conflicts:
        say = " and ".join(f"{' x '.join(map(str, r['size']))} on {r['page']['sheet']}" for r in rs)
        insert("queries", project_id=pid, page_id=rs[0]["page"]["id"], kind="schedule", question=f"Which size is right for footing {mark}?", why=f"The schedules disagree: {say}")
    return len(items)
