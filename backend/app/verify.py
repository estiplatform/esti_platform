"""Checks each line the AI proposes against the documents. Lines that cannot be proven are never given a number.

confirmed  every number is printed in a note or schedule the AI quoted, and the maths checks out
estimate   the numbers are real, but the AI chose which dimension applies, or counted labels, or read a scan
scope      the work is really on the drawing, but its quantity cannot be proven, so it is left open
rejected   the drawing does not say what the AI claims it says
"""
import re

from rapidfuzz import fuzz

from .measure import MeasureError, UNITS, boq_unit, numbers_in, quantity, stated_quantity, value_supported

DIVISIONS = {
    "01": "General requirements", "02": "Existing conditions and demolition", "03": "Concrete", "04": "Masonry",
    "05": "Metals", "06": "Wood, plastics and composites", "07": "Thermal and moisture protection", "08": "Openings",
    "09": "Finishes", "10": "Specialties", "11": "Equipment", "12": "Furnishings", "13": "Special construction",
    "14": "Conveying equipment", "21": "Fire suppression", "22": "Plumbing", "23": "Mechanical (HVAC)",
    "25": "Integrated automation", "26": "Electrical", "27": "Communications", "28": "Electronic safety and security",
    "31": "Earthwork", "32": "Exterior improvements", "33": "Utilities", "34": "Transportation", "35": "Marine",
}
NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
ACTION = re.compile(r"\b(new|remov\w*|demol\w*|replac\w*|repair\w*|install\w*|provide|supply|reinstat\w*|relocat\w*|sister\w*|upgrad\w*|"
                    r"patch\w*|salvag\w*|reinforce|clean\w*|paint\w*|refinish\w*|cut|infill|fill|add(?:ed)?|dispos\w*|modif\w*|make good|disconnect\w*|extend\w*)\b", re.I)
REPEATS = re.compile(r"\b(typ|typical|each|ea|per|every|both)\b", re.I)
MATERIALS = {"steel", "stainless", "galvanized", "concrete", "wood", "timber", "aluminum", "copper", "pvc", "gypsum", "plywood", "glass",
             "brick", "masonry", "vinyl", "ceramic", "rubber", "epoxy", "fibreglass", "fiberglass", "marble", "granite", "stucco"}
LUMBER = re.compile(r"\b(SPF|PSL|LVL|PLYWOOD|OSB|38\s?[xX]\s?\d{2,3}|\d-PLY)", re.I)
SMALL = {"with", "and", "the", "for", "from", "new", "existing", "work", "install", "supply", "provide", "all", "type"}


def _words(t):
    return {w for w in re.findall(r"[a-z]{3,}|[a-z]+\d+", t.lower()) if w not in SMALL}


def grounded(desc, source):
    """Does the description talk about the same thing as the notes it cites?"""
    d, s = _words(desc), _words(source)
    if not d:
        return False
    hit = sum(any(w == x or (len(w) > 4 and len(x) > 4 and (w.startswith(x[:5]) or x.startswith(w[:5]))) for x in s) for w in d)
    return hit / len(d) >= .4


def verify(raw, page, lookup):
    """raw: the AI's proposal, citing note numbers. lookup(ref) -> (page, note) for "n4" or "A2.1:n4".
    lookup.tags(sheet, tag) -> (page, boxes on the drawing, boxes in schedules)."""
    scanned = page["src"] == "ocr"
    desc = re.sub(r"\s+", " ", str(raw.get("description") or "")).strip(" .")[:300]
    if len(desc) < 3:
        return None, "No description"
    cited = []
    for ref in (raw.get("evidence") or [])[:6]:
        got = lookup(str(ref))
        if got and got[1]["kind"] != "dimension" and got not in cited:
            cited.append(got)
    if not any(p["id"] == page["id"] for p, _ in cited):
        return None, "It points to no note on this drawing"
    titles = " ".join(n.get("title", "") for _, n in cited)
    source = (titles + " " + " ".join(n["text"] for _, n in cited)).strip()
    loose = not grounded(desc, source)
    if loose:
        # The model wandered from the note. If the note itself calls for work, keep the note's words and drop the model's numbers.
        own = next((n["text"] for p, n in cited if p["id"] == page["id"] and n["kind"] == "note" and ACTION.search(n["text"])
                    and len(re.findall(r"[A-Za-z]{3,}", n["text"])) >= 4), None)
        if not own or raw.get("action") == "existing":
            return None, f"The note it points to says something else: “{source[:140]}”"
        desc, raw = re.sub(r"\s+", " ", own).strip()[:300], {**raw, "inputs": [], "formula": ""}
    stays = re.match(r"\W*(exist|ex\.)", desc, re.I) or re.match(r"\W*exist", source, re.I)
    if raw.get("action") == "existing" or (stays and not ACTION.search(desc) and not ACTION.search(source)):
        return None, "Existing work that stays as it is"
    if stays and re.search(r"\b(remov|demol)", desc, re.I) and not ACTION.search(source) and not re.search(r"demol|remov", page.get("title") or "", re.I):
        return None, "The drawing only labels this as existing. It does not say to remove it"
    if (_words(desc) & MATERIALS) - _words(source):
        # The AI named a material the drawing does not mention. Take it out.
        for m in (_words(desc) & MATERIALS) - _words(source):
            desc = re.sub(rf"\b{m}\b\s*", "", desc, flags=re.I)
        desc = desc.strip(" ,-")
        if len(desc) < 3:
            return None, "The note does not say what this is made of"
        desc = desc[0].upper() + desc[1:]

    # Grades, product codes (PWF, SPF, HGA10) and sizes decide the price. If one is not in the note, use the note's own words.
    have = re.sub(r"[^A-Z0-9]", "", source.upper())
    codes = [] if desc.isupper() else [c for c in re.findall(r"\b(?=[A-Z0-9-]*[A-Z])[A-Z0-9][A-Z0-9-]+\b", desc) if not re.fullmatch(r"\d+[A-Z]{1,2}", c)]
    printed = {round(v, 4) for v, _ in numbers_in(source)}
    foreign = any(re.sub(r"[^A-Z0-9]", "", c) not in have and not any(lookup.tags("", c)[1:]) for c in codes) \
        or any(v >= 10 and round(v, 4) not in printed for v, _ in numbers_in(desc))
    if foreign:
        own = [n["text"] for p, n in cited if p["id"] == page["id"] and n["kind"] == "note" and len(re.findall(r"[A-Za-z]{3,}", n["text"])) >= 4]
        if not own:
            return None, f"Its sizes or codes are not in the line it points to: “{source[:140]}”"
        desc = re.sub(r"\s+", " ", own[0]).strip()[:300]

    div = re.sub(r"\D", "", str(raw.get("division") or ""))[:2].zfill(2)
    if LUMBER.search(source) and not re.search(r"\bsteel|HSS|\bGA\b", source, re.I):
        div = "06"
    unit = boq_unit(raw.get("unit"))
    item = {"description": desc, "division": div if div in DIVISIONS else "01", "unit": unit or "LS", "qty": None,
            "formula": str(raw.get("formula") or "").strip(), "inputs": [], "status": "scope", "reasons": [],
            "evidence": [{"page_id": p["id"], "sheet": p["sheet"], "quote": n["text"][:400], "boxes": n["boxes"], "for": "item"} for p, n in cited],
            "note": "" if loose else str(raw.get("note") or "").strip()[:400], "own_words": foreign or loose}
    why = item["reasons"]
    soft = []
    if not unit:
        why.append(f"“{raw.get('unit')}” is not a unit this BOQ uses")
        return item, None
    if unit == "LS":
        item.update(qty=1, formula="", reasons=["Lump sum: the work is on the drawing, but it has no measured quantity"] + soft)
        return item, None

    values = {}
    for inp in (raw.get("inputs") or [])[:12]:
        if not isinstance(inp, dict):
            continue
        name = str(inp.get("name") or "").strip()
        if not NAME.match(name) or name in values or name == "ceil":
            why.append("An input has no usable name")
            continue
        label = "quantity" if re.fullmatch(r"[nrd]\d+", name) else name.replace("_", " ")
        cap = label[:1].upper() + label[1:]
        if inp.get("kind") == "count":
            tag = str(inp.get("tag") or "").strip()
            if not tag or not re.search(rf"(?<![A-Z0-9]){re.escape(tag)}(?![A-Z0-9])", desc + " " + source, re.I):
                why.append(f"Nothing links the label “{tag}” to this item")
                continue
            tpage, on, listed = lookup.tags(str(inp.get("from") or ""), tag)
            if not on:
                why.append(f"No “{tag}” labels found to count for {label}")
                continue
            values[name] = (len(on), "ea")
            soft.append(f"Counted {len(on)} “{tag}” labels on {tpage['sheet'] or 'the sheet'}"
                        + (f", leaving out {len(listed)} in schedules" if listed else "") + ". Check that each label is one item")
            item["inputs"].append({"name": name, "kind": "count", "tag": tag, "value": len(on), "unit": "ea", "sheet": tpage["sheet"]})
            item["evidence"].append({"page_id": tpage["id"], "sheet": tpage["sheet"], "quote": tag, "boxes": on, "for": label})
            continue
        iu = str(inp.get("unit") or "").strip().lower()
        iu = {"m²": "m2", "m³": "m3", "each": "ea", "no": "ea", "": "ea"}.get(iu, iu)
        try:
            val = float(inp.get("value"))
        except (TypeError, ValueError):
            why.append(f"{cap} is not given in the documents")
            continue
        if iu not in UNITS:
            why.append(f"{cap} uses an unknown unit")
            continue
        got = lookup(str(inp.get("from") or ""))
        if not got:
            why.append(f"{cap} ({val:g} {iu}) is not traced to a note on the drawings")
            continue
        ipage, note = got
        ok, reason = value_supported(val, iu, note["text"])
        if not ok:
            why.append(f"{cap}: {reason}")
            continue
        if iu == "ea" and str(raw.get("formula") or "").strip() == name and re.search(rf"(?<![\d.])\(?{val:g}\)?\s*(?:each|ea\.?|per)\s+(?:side|end|face|joist|stud|post|column|corner|level|floor|bay)", note["text"], re.I):
            why.append(f"{val:g} is the number in each place, and the note does not say how many places there are")
            continue
        values[name] = (val, iu)
        where = ipage["sheet"] or "the sheet"
        if note["kind"] == "dimension":
            soft.append(f"{cap} {note['text']} is printed on {where}, but check it is the right dimension")
        elif iu == "ea":
            soft.append(f"{cap} {val:g} comes from one note. Multiply it if the detail is used in more than one place")
        elif REPEATS.search(note["text"]):
            soft.append(f"The note for {label} says it repeats. Check how many places it applies to")
        if ipage["src"] == "ocr":
            soft.append(f"{cap} was read from a scan")
        item["inputs"].append({"name": name, "kind": "printed", "value": val, "unit": iu, "sheet": ipage["sheet"]})
        item["evidence"].append({"page_id": ipage["id"], "sheet": ipage["sheet"], "quote": note["text"][:400], "boxes": note["boxes"], "for": label})

    if why or not item["formula"] or not values:
        if not why:
            why.append("The documents do not give a quantity for this")
        why += soft
        return item, None
    try:
        r = quantity(item["formula"], values, unit)
    except MeasureError as e:
        why += [str(e)[0].upper() + str(e)[1:]] + soft
        return item, None
    if any(l != 1 for l in r["literals"]):
        soft.append("The formula multiplies by a plain 2 or 0.5 (for example, both faces of a wall). Check that it applies")
    if scanned and not any("scan" in s for s in soft):
        soft.append("Read from a scanned sheet")
    item["qty"] = r["value"]
    item["status"] = "estimate" if soft else "confirmed"
    item["reasons"] = list(dict.fromkeys(soft))
    return item, None


def apply_stated(items, page, notes):
    """Fill in quantities the notes state outright, and add any such note the AI passed over."""
    seen = set()
    for n in notes.values():
        st = stated_quantity(n["text"]) if n["kind"] == "note" else None
        if not st or n["text"] in seen:
            continue
        seen.add(n["text"])
        value, u, words = st
        value, u = (round(value * .3048, 3), "m") if u == "ft" else (value, u)
        unit = {"ea": "EA", "m": "M", "m2": "SM", "m3": "CM"}[u]
        citing = [i for i in items if any(e["for"] == "item" and e["boxes"] == n["boxes"] for e in i["evidence"])]
        if words.lower().endswith("total"):
            # "HGA10 (2) TOTAL, C/W 4 SCREWS": the total belongs to what is named before it, not to the parts listed after.
            head = n["text"][:n["text"].find(words)]
            for i in [i for i in citing if not grounded(i["description"], head)]:
                citing.remove(i)
                if i["qty"] == value and i["unit"] == unit:
                    i.update(qty=None, status="scope", inputs=[], formula="", reasons=["The total in this note belongs to another part of it"])
        if any(i["qty"] == value for i in citing):
            continue
        rival = any(i["qty"] is not None and i["unit"] != "LS" for i in citing)
        ev = {"page_id": page["id"], "sheet": page["sheet"], "quote": n["text"][:400], "boxes": n["boxes"]}
        if citing and not rival:
            item, sole = citing[0], len(citing) == 1
        else:
            text = re.sub(r"\s+", " ", n["text"])
            item, sole = {"description": text[:300], "division": "06" if LUMBER.search(text) else "01", "note": "",
                          "evidence": [{**ev, "for": "item"}]}, True
            items.append(item)
        item.update(unit=unit, qty=value, formula="stated_quantity", status="confirmed", reasons=[],
                    inputs=[{"name": "stated_quantity", "kind": "printed", "value": value, "unit": u, "sheet": page["sheet"]}])
        if rival:
            item["reasons"].append("Another line taken from the same note has a different quantity. Compare the two")
        if not sole:
            item["reasons"].append(f"The note states “{words}” but describes several things. Check that the number belongs to this one")
        if page["src"] == "ocr":
            item["reasons"].append("Read from a scanned sheet")
        if item["reasons"]:
            item["status"] = "estimate"
    return items


def drop_echoes(items):
    """A line that only repeats a note adds nothing if another line already covers that note."""
    key = lambda i: str(i["evidence"][0]["boxes"])
    covered = {key(i) for i in items if not i.get("own_words")}
    out = [i for i in items if not (i.get("own_words") and i["qty"] is None and key(i) in covered)]
    for i in out:
        i.pop("own_words", None)
    return out


def flag_repeats(items):
    """The same work often appears on a plan and again on a detail. Say so rather than double-count silently."""
    out = {}
    for i, a in enumerate(items):
        for b in items[:i]:
            if a["page_id"] != b["page_id"] and a["unit"] == b["unit"] and a["division"] == b["division"] \
                    and fuzz.token_sort_ratio(a["description"].lower(), b["description"].lower()) >= 86:
                out[a["id"]] = b["id"]
                break
    return out
