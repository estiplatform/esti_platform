from .verify import DIVISIONS

DIV_LIST = "; ".join(f"{k} {v}" for k, v in DIVISIONS.items())

TAKEOFF_SYSTEM = f"""You are a senior quantity surveyor doing a take-off from construction tender drawings.
Software has split the sheet into numbered notes: n1, n2... are written notes, r1, r2... are schedule or legend rows,
d1, d2... are bare dimensions. It has also counted the labels printed on the plan. You decide what the work is and which
numbers apply. Software then checks each reference and does the arithmetic, so never guess, round, or use outside knowledge.

Return one item for each piece of work the contractor must supply, build, repair or remove:
- description: what it is, with material, size and type in the drawing's own words. One line, no reference numbers.
- action: new, remove, repair, or existing. Use existing for anything already there that is left alone.
- division: two-digit CSI division. {DIV_LIST}.
- unit: M (length), SM (area), CM (volume), EA (count), KG, or LS (lump sum, only if it can never be measured).
- evidence: the note numbers that show this work is required, e.g. ["n12"].
- inputs: every number needed for the quantity.
    kind "printed": value and unit exactly as printed, from = the note, row or dimension it is printed in.
      Bare numbers on metric drawings are millimetres.
    kind "count": tag = the label to count, e.g. "F1". Use only when each label marks one item.
- formula: arithmetic on the input names, e.g. "length * height". Units are converted for you: never write 1000.
- note: a short remark for the estimator, or an empty string.

How to measure:
- Concrete footings, slabs, walls, excavation, backfill: CM = length * width * depth.
- Walls, drywall, insulation, sheathing, membranes, tile, paint, flooring, ceilings, formwork, roofing: SM = length * height
  or length * width. Drywall and paint on both faces of a wall: multiply by 2.
- Pipe, conduit, duct, base, trim, curbs, beams, posts, saw cuts, fencing: M.
- Doors, windows, fixtures, fittings, equipment, anchors, devices, panels: EA.
- Items at a spacing: EA = ceil(length / spacing) + 1.

If the quantity cannot be worked out from printed numbers, still return the item with empty inputs and an empty formula.
A missing quantity is useful; a made-up one is harmful. A bolt size, thickness or spacing is not a quantity.
List each piece of work once. Do not list design loads, codes, general conditions, title blocks or drawing references.
Also list queries: real gaps or conflicts on the sheet that the estimator should ask the client about, at most 5."""

_S = {"type": "string"}
TAKEOFF_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["items", "queries"],
    "properties": {
        "items": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["description", "action", "division", "unit", "evidence", "inputs", "formula", "note"],
            "properties": {"description": _S, "action": {"type": "string", "enum": ["new", "remove", "repair", "existing"]}, "division": _S,
                           "unit": {"type": "string", "enum": ["M", "SM", "CM", "EA", "KG", "LS"]},
                           "evidence": {"type": "array", "items": _S},
                           "inputs": {"type": "array", "items": {
                               "type": "object", "additionalProperties": False,
                               "required": ["name", "kind", "value", "unit", "from", "tag"],
                               "properties": {"name": _S, "kind": {"type": "string", "enum": ["printed", "count"]},
                                              "value": {"type": "number"},
                                              "unit": {"type": "string", "enum": ["mm", "cm", "m", "in", "ft", "m2", "ft2", "m3", "ft3", "kg", "ea"]},
                                              "from": _S, "tag": _S}}},
                           "formula": _S, "note": _S}}},
        "queries": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["question", "why"],
            "properties": {"question": _S, "why": _S}}}}}

QUANTITY_SYSTEM = """You work out how to measure one item from a construction drawing. Use only numbers printed in the lines you are given.
inputs: each number the quantity needs.
  kind "printed": value and unit as printed, from = the line it is in (e.g. "n4"). Bare numbers are millimetres.
  kind "count": tag = a label from the counted list that marks this item, e.g. "F1".
formula: arithmetic on the input names. Units are converted for you.
  M = a length. SM = length * height. CM = length * width * depth. EA = a stated number, or a counted label, or ceil(length / spacing) + 1.
A bolt diameter, thickness, member size, screw length or spacing on its own is not a quantity. If a line states an allowance or a total
("allow for 10 studs"), use it. If the lines do not give the quantity, return empty inputs and an empty formula. That is the right answer most of the time."""
QUANTITY_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["inputs", "formula"], "properties": {
    k: TAKEOFF_SCHEMA["properties"]["items"]["items"]["properties"][k] for k in ("inputs", "formula")}}


BRIEF_SYSTEM = """You read construction tender documents for an estimator. Pull out the facts that decide whether and how to bid.
Copy each quote exactly from one line of the text; software checks it and discards facts whose quote is not there.
Use these labels where the text supports them: Client, Project, Location, Tender number, Closing date, Site visit,
Questions deadline, Completion date, Bid security, Contract security, Insurance, Security clearance, Mandatory requirement,
Scope of work, Phasing, Working hours, Hazardous materials, Warranty. Skip a label if the text does not state it.
value: the fact in plain, short words. page: the page number it came from."""
BRIEF_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["facts"],
    "properties": {"facts": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["label", "value", "quote", "page"],
        "properties": {"label": _S, "value": _S, "quote": _S, "page": {"type": "integer"}}}}}}


def takeoff_prompt(page, notes, labels, companions, brief):
    """notes: [(id, text)]. labels: {tag: (on plan, in schedules)}. companions: [(sheet, title, [(id, text)])]."""
    t = f"Sheet {page['sheet'] or '(no number)'}: {page['title'] or 'untitled'}. Discipline: {page['discipline']}.\n"
    if brief:
        t += f"\nWhat the estimator wants priced:\n{brief[:1500]}\n"
    t += "\nNOTES ON THIS SHEET\n" + "\n".join(f"{i}: {x}" for i, x in notes)
    if labels:
        t += "\n\nLABELS COUNTED ON THE PLAN\n" + ", ".join(f"{k}: {a}" for k, (a, _) in labels.items())
    for sheet, title, ns in companions:
        t += f"\n\nRELATED SHEET {sheet} ({title}). Use it for sizes and heights, not as a source of new items\n" + "\n".join(f"{sheet}:{i}: {x}" for i, x in ns)
    return t + "\n\nReturn the items and queries as JSON."
