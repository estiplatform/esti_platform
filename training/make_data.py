"""Practice drawings with known answers.

Every note is written by this script, so the right answer is known exactly and no model's guess is ever used as a label.
Each answer is also run through the app's own checks: one that the app would not accept is not used for training.
Run with the backend's Python:  python make_data.py <out folder> [how many]
"""
import json
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import prompts  # noqa: E402
from app.verify import verify  # noqa: E402

R = random.Random(7)
pick = lambda *a: R.choice(a)
MM = lambda a, b, step=50: R.randrange(a, b + 1, step)


def P(name, value, unit, src=None):
    return {"name": name, "kind": "printed", "value": value, "unit": unit, "from": src or "@", "tag": ""}


def C(name, tag):
    return {"name": name, "kind": "count", "value": 0, "unit": "ea", "from": "", "tag": tag}


def I(description, division, unit, inputs=(), formula="", action="new", note="", src=None):
    return {"description": description, "action": action, "division": division, "unit": unit, "evidence": [src or "@"],
            "inputs": list(inputs), "formula": formula, "note": note}


def say(s):
    """Drawing capitals to a readable line, keeping sizes and product codes as printed."""
    s = " ".join(w if re.search(r"\d", w) or w in ("HSS", "LED", "EMT", "PVC", "PWF", "SPF", "SBS", "EPS", "XPS", "HDPE", "GRK", "TYP.", "O.C.", "C/W") else w.lower() for w in s.split())
    return s[:1].upper() + s[1:]


THING_EA = [("38x89 SPF STUDS", "06"), ("38x140 STUDS", "06"), ("CEDAR SHINGLES BUNDLES", "07"), ("CEILING HANGERS", "09"), ("CLAY BRICKS", "04"), ("CONCRETE BLOCKS", "04"),
            ("FLOOR JOISTS", "06"), ("ROOF RAFTERS", "06"), ("DECK BOARDS", "06"), ("STAIR TREADS", "06"), ("BALUSTERS", "05"), ("PIPE HANGERS", "22"), ("ROOF VENTS", "07"),
            ("SPRINKLER HEADS", "21"), ("DUPLEX RECEPTACLES", "26"), ("LED FIXTURES", "26"), ("SMOKE DETECTORS", "28"), ("SUPPLY DIFFUSERS", "23"), ("FLOOR DRAINS", "22"), ("STEEL LINTELS", "05")]
THING_M = [("PWF SILL PLATE", "06"), ("RUBBER BASE", "09"), ("METAL FLASHING", "07"), ("CONCRETE CURB", "32"), ("150Ø PVC DRAIN PIPE", "33"), ("75Ø COPPER PIPE", "22"), ("CABLE TRAY", "26"),
           ("CHAIN LINK FENCE", "32"), ("STEEL HANDRAIL", "05"), ("GLULAM BEAM", "06"), ("PERFORATED DRAIN TILE", "33"), ("SEALANT JOINT", "07"), ("CROWN MOULDING", "06"), ("27Ø EMT CONDUIT", "26"), ("300Ø SPIRAL DUCT", "23")]
THING_SM = [("GYPSUM BOARD", "09"), ("VINYL FLOORING", "09"), ("CERAMIC TILE", "09"), ("PLYWOOD SHEATHING", "06"), ("SBS ROOF MEMBRANE", "07"), ("RIGID INSULATION", "07"), ("ACOUSTIC CEILING TILE", "09"),
            ("VAPOUR BARRIER", "07"), ("EPOXY FLOOR COATING", "09"), ("ASPHALT PAVING", "32"), ("CEMENT BOARD SIDING", "07"), ("CARPET TILE", "09"), ("METAL CLADDING", "07")]
THING_CM = [("CONCRETE SLAB", "03"), ("CONCRETE PAD", "03"), ("HOUSEKEEPING PAD", "03"), ("GRANULAR BASE", "31"), ("CONCRETE FOOTING", "03"), ("CONCRETE GRADE BEAM", "03")]
FAST = [("12Ø ANCHOR BOLTS", "05"), ("16Ø THREADED RODS", "05"), ("10M DOWELS", "03"), ("15M DOWELS", "03"), ("STEEL CLIPS", "05"), ("SIMPSON LUS28 HANGERS", "05"), ("WOOD BLOCKING", "06"),
        ("8Øx200 STRUCTURAL SCREWS", "05"), ("Z-GIRTS", "05"), ("SIMPSON H2.5A TIES", "05"), ("BRICK TIES", "04"), ("PIPE SUPPORTS", "22")]
OLD = ["WALL", "FOOTING", "STEEL COLUMN", "DUCT", "SLAB ON GRADE", "WOOD JOISTS", "BRICK VENEER", "ROOF DRAIN", "PANELBOARD", "MANHOLE", "CATCH BASIN", "CONCRETE STAIR", "TIMBER TRUSS", "PARTITION", "WATER MAIN", "HANDRAIL"]
NEW = ["NEW", "NEW", "PROVIDE NEW", "SUPPLY AND INSTALL", "INSTALL NEW", "INSTALL", "CONTRACTOR TO SUPPLY & INSTALL", ""]
TAIL = ["", "", "", " TO MATCH EXISTING", " AS SHOWN", ", PRIME AND PAINT", ", SEE SPECIFICATIONS", " C/W ALL FASTENERS"]


# ---- Notes. Each returns [(text, [items])]. "@" stands for the note's own number.
def stated_count():
    (t, d), n = R.choice(THING_EA), R.randrange(2, 60)
    form = R.randrange(4)
    if form == 0:
        return f"ALLOW FOR REPLACEMENT OF {n} {t}", [I(f"Replacement of {say(t).lower()}", d, "EA", [P("quantity", n, "ea")], "quantity", "repair", "Stated allowance")]
    if form == 1:
        return f"{pick(*NEW)} {t}, ({n}) TOTAL".strip(), [I(f"New {say(t).lower()}", d, "EA", [P("quantity", n, "ea")], "quantity")]
    if form == 2:
        return f"REMOVE {t}, QTY: {n}", [I(f"Remove {say(t).lower()}", d, "EA", [P("quantity", n, "ea")], "quantity", "remove")]
    return f"{pick(*NEW)} {t}{R.choice(TAIL)}. ({n} LOCATIONS TOTAL)".strip(), [I(f"New {say(t).lower()}", d, "EA", [P("locations", n, "ea")], "locations")]


def stated_length():
    t, d = R.choice(THING_M)
    v, u = (round(R.uniform(2, 90), pick(1, 1, 2, 3)), "m") if R.random() < .6 else (MM(1200, 9800), "mm")
    show = f"{v}{pick('', ' ')}{u}" if u == "m" or R.random() < .5 else str(v)
    act, verb = pick(("new", "NEW"), ("new", "PROVIDE"), ("remove", "REMOVE"), ("repair", "REPLACE"))
    text = pick(f"{verb} {t}, {show} LONG", f"{verb} {t} - LENGTH {show}", f"{verb} {show} OF {t}", f"{verb} {t}, ALLOW FOR {show if u == 'm' else str(v / 1000) + 'm'}")
    if "ALLOW" in text and u == "mm":
        v, u = v / 1000, "m"
    return text, [I(say(f"{verb} {t}"), d, "M", [P("length", v, u)], "length", act)]


def area():
    (t, d), w, h = R.choice(THING_SM), MM(900, 12000), MM(900, 4200)
    act, verb = pick(("new", "NEW"), ("new", "INSTALL"), ("remove", "REMOVE"), ("repair", "REPLACE"))
    if R.random() < .3:
        a = round(R.uniform(3, 400), 1)
        return f"{verb} {t}, {a} {pick('m2', 'm²', 'sq.m')}", [I(say(f"{verb} {t}"), d, "SM", [P("area", a, "m2")], "area", act)]
    return f"{verb} {t}, {w} x {h}{pick('', 'mm')} AREA", [I(say(f"{verb} {t}"), d, "SM", [P("length", w, "mm"), P("width", h, "mm")], "length * width", act)]


def volume():
    (t, d), l, w, k = R.choice(THING_CM), MM(600, 9000), MM(300, 4000), pick(100, 125, 150, 200, 250, 300, 450)
    return f"{pick('NEW', 'PROVIDE')} {t} {l} x {w} x {k} {pick('THK.', 'DEEP', 'THICK', 'DP')}", \
        [I(f"New {t.lower()}, {k} mm thick", d, "CM", [P("length", l, "mm"), P("width", w, "mm"), P("thickness", k, "mm")], "length * width * thickness")]


def spaced_with_length():
    (t, d), (f, fd), l, s = R.choice(THING_M), R.choice(FAST), MM(1500, 12000), pick(200, 300, 400, 450, 600, 900, 1200)
    return f"NEW {t} {l} LONG C/W {f} @ {s} O.C.", [
        I(say("NEW " + t), d, "M", [P("length", l, "mm")], "length"),
        I(f"{say(f)} at {s} mm on centre", fd, "EA", [P("length", l, "mm"), P("spacing", s, "mm")], "ceil(length / spacing) + 1")]


def spaced_alone():
    (f, d), s = R.choice(FAST), pick(200, 300, 400, 450, 600, 900, 1200)
    return pick(f"{f} @ {s}mm O.C.", f"NEW {f} @ {s} O.C. STAGGERED", f"PROVIDE {f} AT {s}mm C/C, MIN. 100mm EMBED"), \
        [I(f"{say(f)} at {s} mm on centre", d, "EA", note="The length they run along is not given")]


def each_place():
    (f, d), n = R.choice(FAST), pick(2, 3, 4)
    return f"({n}) {f} {pick('EACH SIDE OF BEAM', 'EA. SIDE', 'PER JOIST', 'EACH END', 'AT EACH POST')}", [I(say(f), d, "EA", note=f"{n} in each place. The number of places is not given")]


def open_work():
    (t, d), u = R.choice([(x, "EA") for x in THING_EA] + [(x, "M") for x in THING_M] + [(x, "SM") for x in THING_SM])
    act, verb = pick(("new", "NEW"), ("new", "PROVIDE"), ("new", "INSTALL"), ("remove", "REMOVE"), ("remove", "DEMOLISH"), ("repair", "REPAIR"))
    return f"{verb} {t}{R.choice(TAIL)}{pick('', '', ' (TYP.)', ', SEE PLAN')}", [I(say(f"{verb} {t}"), d, u, action=act)]


def replace_both():
    (t, d), old = R.choice(THING_SM), R.choice(OLD)
    return f"REMOVE EXISTING {old} AND INSTALL NEW {t}", [I(f"Remove existing {old.lower()}", "02", "EA", action="remove"), I(f"Install new {t.lower()}", d, "SM")]


def not_work():
    old, (t, _), (f, _) = R.choice(OLD), R.choice(THING_SM + THING_M), R.choice(FAST)
    n = pick(12, 19, 25, 38, 50, 75, 100, 150)
    return pick(
        f"EXISTING {old}", f"EXIST. {old} TO REMAIN", f"EX. {old} (TYP.)", f"EXISTING {old}, SIZE UNKNOWN", f"EXISTING - {old} GL {pick(*'ABCDE')}",
        f"MIN. {n}mm EDGE DISTANCE", f"MAX. {n}mmØ OPENING", f"MINIMUM {n}mm COVER TO REINFORCING", f"MAXIMUM HOLE DIAMETER {n}mm", f"{n}mm MIN. LAP",
        f"UPGRADE - {old} DETAIL", f"TYPICAL {t} DETAIL", f"SECTION {pick(*'ABCD')}-{pick(*'ABCD')}", "KEY PLAN", "NORTH ELEVATION", f"{old} SCHEDULE", "SCALE 1:50", "NOT FOR CONSTRUCTION", "SEE PLAN",
        "ALL DIMENSIONS ARE IN MILLIMETRES UNLESS NOTED OTHERWISE", "CONTRACTOR TO VERIFY ALL DIMENSIONS ON SITE BEFORE STARTING WORK", "DO NOT SCALE DRAWINGS",
        "ALL WORK TO CONFORM TO THE NATIONAL BUILDING CODE", f"{t} INSTALLED PER MANUFACTURER'S WRITTEN INSTRUCTIONS", "CONCRETE STRENGTH 30 MPa AT 28 DAYS", "DESIGN SNOW LOAD 2.4 kPa",
        "SUBMIT SHOP DRAWINGS FOR REVIEW", f"FOR {t} SEE SPECIFICATION SECTION {R.randrange(3, 33):02d} {R.randrange(10, 99)} 00", f"T.O. SLAB EL. {R.randrange(95, 105)}.{R.randrange(100, 999)}",
        "ISSUED FOR TENDER", f"REFER TO DRAWING {pick(*'ASMEC')}{R.randrange(100, 600)}", f"PRE-DRILL {f} TO PREVENT SPLITTING"), []


def scheduled():
    """A schedule of marked items, with the marks counted on the plan."""
    kind = R.randrange(3)
    out, labels, start = [], {}, R.randrange(1, 4)
    if kind == 0:
        pre, title = pick(("F", "FOOTING SCHEDULE MARK SIZE"), ("PF", "PAD FOOTING SCHEDULE MARK SIZE REINFORCING"), ("SF", "SPREAD FOOTING SCHEDULE TYPE L x W x D"))
        for k in range(start, start + R.randrange(1, 4)):
            m, a, b, d = f"{pre}{k}", MM(600, 3000, 100), MM(600, 3000, 100), pick(250, 300, 350, 400, 500)
            labels[m] = R.randrange(1, 15)
            out.append((title, f"{m} | {a} x {b} x {d} | {R.randrange(3, 9)}-15M E.W.", [I(f"Concrete footing {m}, {a} x {b} x {d} mm", "03", "CM", [C("count", m), P("length", a, "mm"), P("width", b, "mm"), P("depth", d, "mm")], "count * length * width * depth")]))
    elif kind == 1:
        for k in range(start, start + R.randrange(1, 4)):
            m, a, h, t = f"D{k}", pick(760, 810, 900, 1000), pick(2030, 2100, 2150), pick("HOLLOW METAL DOOR", "SOLID CORE WOOD DOOR", "GLAZED ALUMINUM DOOR")
            labels[m] = R.randrange(1, 20)
            out.append(("DOOR SCHEDULE MARK SIZE TYPE", f"{m} | {a} x {h} | {t}", [I(f"{say(t)} {m}, {a} x {h} mm", "08", "EA", [C("count", m)], "count")]))
    else:
        for k in range(start, start + R.randrange(1, 4)):
            m, (t, d) = f"{pick('L', 'EF', 'FD', 'WC')}{k}", pick(("LED TROFFER 600 x 1200", "26"), ("EXHAUST FAN 120 L/s", "23"), ("FLOOR DRAIN 100Ø", "22"), ("WALL HUNG LAVATORY", "22"))
            if m in labels:
                continue
            labels[m] = R.randrange(1, 40)
            out.append(("EQUIPMENT SCHEDULE TAG DESCRIPTION", f"{m} | {t}", [I(f"{say(t)}, tag {m}", d, "EA", [C("count", m)], "count")]))
    return out, labels


NOTES = [(stated_count, 3), (stated_length, 3), (area, 2), (volume, 2), (spaced_with_length, 2), (spaced_alone, 3), (each_place, 1.5), (open_work, 4), (replace_both, 1), (not_work, 12)]


def rough(t):
    """Drawings are untidy: numbering, odd spacing, lower case, a letter misread on a scan."""
    x = R.random()
    if x < .12:
        return f"{R.randrange(1, 15)}. {t}"
    if x < .18:
        return "- " + t
    if x < .24:
        return t.replace("Ø", "⌀")
    if x < .28:
        return t.capitalize() if not re.search(r"\d", t) else t
    return t


class Look:
    def __init__(self, page, notes, labels):
        self.page, self.notes, self.labels = page, notes, labels

    def __call__(self, ref):
        n = self.notes.get(ref)
        return (self.page, n) if n else None

    def tags(self, ref, tag):
        return self.page, [[0, 0, 1, 1]] * self.labels.get(tag, 0), []


def sheet():
    """One practice sheet: (prompt, answer), with every answer line proven by the app's own checks."""
    funcs, weights = zip(*NOTES)
    page = {"id": 1, "sheet": f"{pick(*'SAMEC')}{R.randrange(1, 9)}{pick('.', '0')}{R.randrange(0, 9)}", "title": pick("SECTIONS AND DETAILS", "FLOOR PLAN", "FOUNDATION PLAN", "ROOF PLAN", "REPAIR DETAILS", "UPGRADE DETAILS", "ENLARGED PLAN", "WALL SECTIONS"),
            "discipline": pick("Structural", "Architectural", "Mechanical", "Civil", "Electrical"), "src": "text"}
    notes, items, seen = {}, [], set()
    for k in range(1, R.randrange(5, 17)):
        text, its = R.choices(funcs, weights)[0]()
        text = rough(text)
        if text in seen:
            continue
        seen.add(text)
        ref = f"n{len(notes) + 1 + R.choice((0, 0, 0, 1))}"
        while ref in notes:
            ref = f"n{int(ref[1:]) + 1}"
        notes[ref] = {"text": text, "boxes": [[0, len(notes), 1, 1]], "kind": "note", "title": ""}
        items += [json.loads(json.dumps(i).replace('"@"', f'"{ref}"')) for i in its]
    labels = {}
    if R.random() < .3:
        rows, labels = scheduled()
        for j, (title, text, its) in enumerate(rows, 1):
            notes[f"r{j}"] = {"text": text, "boxes": [[1, j, 1, 1]], "kind": "schedule", "title": title}
            items += [json.loads(json.dumps(i).replace('"@"', f'"r{j}"')) for i in its]
    if R.random() < .3:
        labels[f"GB-{R.randrange(10, 99)}"] = R.randrange(1, 4)
    look, kept = Look(page, notes, labels), []
    for i in items:
        got, _ = verify(json.loads(json.dumps(i)), page, look)
        if not got or bool(i["formula"]) != (got["qty"] is not None):
            continue
        if any(k["description"].lower() == i["description"].lower() for k in kept):
            continue
        kept.append(i)
    if len(kept) < len(items):
        return None  # keep only sheets whose full answer is proven, so the answer never leaves work out
    prompt = prompts.takeoff_prompt(page, [(k, v["text"]) for k, v in notes.items()], {k: (v, 0) for k, v in labels.items()}, [], "")
    return {"system": prompts.TAKEOFF_SYSTEM, "user": prompt, "answer": json.dumps({"items": kept, "queries": []}, ensure_ascii=False)}


def question():
    """One item and its own lines: how is it measured?"""
    funcs = [f for f, _ in NOTES[:-1]]
    text, its = R.choice(funcs)()
    text, i, ref, labels, title = rough(text), R.choice(its), f"n{R.randrange(1, 60)}", {}, ""
    if R.random() < .2:
        rows, labels = scheduled()
        title, text, its = R.choice(rows)
        i, ref = its[0], f"r{R.randrange(1, 20)}"
        labels = {k: v for k, v in labels.items() if text.startswith(k + " ")}
    i = json.loads(json.dumps(i).replace('"@"', f'"{ref}"'))
    page = {"id": 1, "sheet": "S1", "title": "PLAN", "discipline": "Structural", "src": "text"}
    got, _ = verify(i, page, Look(page, {ref: {"text": text, "boxes": [[0, 0, 1, 1]], "kind": "note" if not title else "schedule", "title": title}}, labels))
    if not got or bool(i["formula"]) != (got["qty"] is not None):
        return None
    ask = f"Item: {i['description']}\nUnit: {i['unit']}\n\nLINES\n{ref}: {title + ' / ' if title else ''}{text}"
    if labels:
        ask += "\n\nCOUNTED LABELS\n" + ", ".join(f"{k}: {v}" for k, v in labels.items())
    return {"system": prompts.QUANTITY_SYSTEM, "user": ask, "answer": json.dumps({"inputs": i["inputs"], "formula": i["formula"]}, ensure_ascii=False)}


if __name__ == "__main__":
    out, n = Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 900
    out.mkdir(parents=True, exist_ok=True)
    made, tried, seen = [], 0, set()
    while len(made) < n:
        tried += 1
        x = sheet() if len(made) % 3 else question()
        if x and x["user"] not in seen:
            seen.add(x["user"])
            made.append(x)
    R.shuffle(made)
    cut = n - 40
    for name, part in (("train", made[:cut]), ("check", made[cut:])):
        (out / f"{name}.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in part), "utf8")
    print(f"{cut} to train on, 40 kept back. {tried} tried")
