"""Lines without a quantity that are not separate work are set aside, with the reason, so the open list is only real gaps.

Nothing is deleted, a line with a quantity is never touched, and a person can bring any line back.
aside: "" counts, "keep" a person brought it back, anything else is the reason it does not count.
"""
import re

from rapidfuzz import fuzz

from .measure import quantity
from .store import db, rows, update

REMOVE = re.compile(r"\b(remov\w*|demol\w*|dispos\w*|salvag\w*|strip\w*|replac\w*|cut)\b", re.I)
EXISTING = re.compile(r"\b(exist\w*|ex\.)", re.I)
LIMIT = re.compile(r"^\W*(?:max|min)(?:imum)?\b|\bmax(?:imum)?\.?\s*(?:quantity|hole|\d)|\bedge distance\b", re.I)
NOTES_SHEET = re.compile(r"GENERAL NOTES|TYPICAL DETAIL|LEGEND|ABBREVIATION", re.I)
HEADING = re.compile(r"^(?:UPGRADE|EXISTING)\b[^.;,]*(?:TYP\.)?$|(?<!SEE )(?<!TYP\. )\bDETAILS?$")
PLACE = re.compile(r"\b(east|west|north|south|left|right|upper|lower|top|bottom|GL ?[A-Z0-9]+|first|second|third)\b", re.I)
SKIP = {"existing", "removal", "remove", "removed", "demolition", "demolish", "replacement", "new", "and", "the", "with", "from", "for"}
CODE = re.compile(r"\b[A-Z]{2,}\d{2,}[A-Z0-9-]*\b")
SPACING = re.compile(r"(?:@|\bat)\s*(\d{2,4}(?:\.\d+)?)\s*(mm|in|\")?\s*(?:o\.?\s?/?\s?c\b|c\s?/\s?c\b|on cent)", re.I)
PIPE = re.compile(r"\bpipes?\b|\bsanitary lines?\b", re.I)
NOT_PIPE = re.compile(r"^\W*exist|\b(connect\w*|tie|seal|penetrat\w*|trench|bedding|slab|remov\w*|demol\w*|cctv|clean\w*|inspect\w*|fittings?)\b", re.I)


def quotes(i):
    return [e["quote"] for e in i["evidence"] if e.get("for") == "item"]


def asked_to_remove(desc, text):
    """Does any note on the sheet call for removing the thing this line names?"""
    named = {w[:5] for w in re.findall(r"[a-z]{4,}", desc.lower()) if w not in SKIP}
    return any(REMOVE.search(s) and named & {w[:5] for w in re.findall(r"[a-z]{4,}", s.lower())} for s in re.split(r"[.;]|\n(?=\W*(?:NEW|EXIST|\d+\.))", text))


def not_work(i, title, text=""):
    """Why this line is not a piece of work to price, or an empty string."""
    q = quotes(i)
    if not q:
        return ""
    if re.search(r"\b(remov|demol)", i["description"], re.I) and any(EXISTING.search(x) for x in q) and not any(REMOVE.search(x) for x in q):
        return "" if REMOVE.search(title) or asked_to_remove(i["description"], text) else "The drawing only labels this as existing. It does not say to remove it"
    if LIMIT.search(q[0]) or LIMIT.search(i["description"]):
        return "This is a limit or a rule to follow, not a quantity of work"
    if NOTES_SHEET.search(title):
        return "This comes from a typical details sheet, which shows how to build it. The plans show where and how many"
    if all(x.isupper() and len(x.split()) <= 12 and HEADING.search(x.strip()) for x in q):
        return "This is the heading of a detail. The lines under it hold the work"
    return ""


def pipe(d):
    """Nominal size of a run of new pipe, or None."""
    m = re.search(r"(?<![\d.])(\d{2,3})\s*mm", d)
    return int(m[1]) if m and PIPE.search(d) and not NOT_PIPE.search(d) else None


def same(a, b):
    """Is line a, which has no quantity, the same work as line b?"""
    if a["unit"] != b["unit"]:
        return False
    if a["unit"] == "M" and b["source"] == "table" and pipe(a["description"]) and pipe(a["description"]) == pipe(b["description"]):
        return True
    x, y = a["description"], b["description"]
    if bool(REMOVE.search(x)) != bool(REMOVE.search(y)) or a["division"] != b["division"]:
        return False
    marks = lambda s: ({m.upper() for m in PLACE.findall(s)}, set(CODE.findall(s.upper())))
    if marks(x)[0] != marks(y)[0]:
        return False  # the east side and the west side are two pieces of work
    cx, cy = marks(x)[1], marks(y)[1]
    if a["page_id"] == b["page_id"] and spacing(a) and spacing(a) == spacing(b) and quotes(a)[:1] == quotes(b)[:1] and (not cx or not cy or cx & cy):
        return True  # one note, one spacing, written up twice
    return cx == cy and re.findall(r"[\d./]+", x) == re.findall(r"[\d./]+", y) and fuzz.token_sort_ratio(x.lower(), y.lower()) >= 86


def refresh(pid):
    # A set-aside line a person has measured is there to compare with the line that counts, so it stays aside.
    db().execute("update items set aside='' where project_id=? and qty is null and aside not in ('','keep')", (pid,))
    its = rows("select i.*, coalesce(p.title,'') page_title, coalesce(p.text,'') page_text from live_items i left join pages p on p.id=i.page_id where i.project_id=? order by i.id", pid)
    left = []
    for i in its:
        i["open"] = i["qty"] is None and not i["reviewed"] and i["aside"] != "keep" and i["source"] == "ai"
        why = not_work(i, i["page_title"], i["page_text"]) if i["open"] else ""
        if why:
            update("items", i["id"], aside=why)
        else:
            left.append(i)
    # Best line first: one with a quantity, then one a person kept, then the one that says most.
    left.sort(key=lambda i: (i["qty"] is None, i["open"], spacing(i) is None, -len(i["description"]), i["id"]))
    kept = []
    for i in left:
        twin = next((k for k in kept if same(i, k)), None) if i["open"] else None
        if twin:
            where = "the client's price table" if twin["source"] == "table" else twin["ref"] or "another line"
            update("items", i["id"], aside=f"Already listed: “{twin['description'][:120]}” ({where})")
        else:
            kept.append(i)


def spacing(i):
    """The one printed spacing of a counted item, as (value, unit), so a length is all that is missing. None if there is no single one."""
    if i["unit"] != "EA" or i["qty"] is not None:
        return None
    found = {(float(v), {"\"": "in"}.get(u.lower(), u.lower()) or "mm") for v, u in SPACING.findall(i["description"])}
    if not found and not sum(len(CODE.findall(q)) for q in quotes(i)[:1]) > 1:
        found = {(float(v), {"\"": "in"}.get(u.lower(), u.lower()) or "mm") for q in quotes(i)[:1] for v, u in SPACING.findall(q)}
    return found.pop() if len(found) == 1 else None


def along(i, length):
    """Fill in a line from the length a person gives and the spacing the drawing prints."""
    value, unit = spacing(i)
    formula = "ceil(length / spacing) + 1"
    qty = quantity(formula, {"length": (length, "m"), "spacing": (value, unit)}, "EA")["value"]
    return {"qty": qty, "formula": formula, "status": "estimate", "reviewed": 1,
            "inputs": [{"name": "length", "kind": "entered", "value": length, "unit": "m", "sheet": ""},
                       {"name": "spacing", "kind": "printed", "value": value, "unit": unit, "sheet": i["ref"]}],
            "reasons": [f"One every {value:g} {unit} along the {length:g} m you entered, with one at each end"]}
