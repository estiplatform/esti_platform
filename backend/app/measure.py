"""Quantities are worked out here, in code, and never by the AI.

A value carries its dimension: length exponent and mass exponent. Multiplying two
lengths gives an area, dividing a length by a spacing gives a count, and adding a
length to an area is an error. That catches the classic take-off mistakes.
"""
import ast
import math
import re

UNITS = {  # to metres / kilograms, with (length, mass) dimension
    "mm": (0.001, (1, 0)), "cm": (0.01, (1, 0)), "m": (1.0, (1, 0)),
    "in": (0.0254, (1, 0)), "ft": (0.3048, (1, 0)),
    "mm2": (1e-6, (2, 0)), "m2": (1.0, (2, 0)), "ft2": (0.09290304, (2, 0)),
    "m3": (1.0, (3, 0)), "ft3": (0.028316846592, (3, 0)), "yd3": (0.764554857984, (3, 0)),
    "kg": (1.0, (0, 1)), "ea": (1.0, (0, 0)),
}
BOQ_UNITS = {"M": (1, 0), "SM": (2, 0), "CM": (3, 0), "KG": (0, 1), "EA": (0, 0), "LS": (0, 0)}
UNIT_NAMES = {"M": "metres", "SM": "square metres", "CM": "cubic metres", "KG": "kilograms",
              "EA": "a count", "LS": "a lump sum"}
UNIT_ALIASES = {
    "M": "M", "LM": "M", "METRE": "M", "METER": "M", "L.M": "M", "SM": "SM", "M2": "SM", "M²": "SM",
    "SQM": "SM", "CM": "CM", "M3": "CM", "M³": "CM", "CUM": "CM", "EA": "EA", "EACH": "EA", "NO": "EA",
    "UNIT": "EA", "UNITS": "EA", "PCS": "EA", "LS": "LS", "LOT": "LS", "L.S": "LS", "SUM": "LS", "KG": "KG",
}
# The only bare numbers a formula may contain. Anything else has to be a sourced input.
ALLOWED_LITERALS = {0.5, 1, 2}


class MeasureError(ValueError):
    pass


def boq_unit(raw):
    return UNIT_ALIASES.get(str(raw or "").strip().upper().rstrip("."))


def evaluate(formula: str, inputs: dict) -> dict:
    """inputs: name -> (value, unit). Returns value in base units, dimension and literals used."""
    literals = []

    def run(n):
        if isinstance(n, ast.Expression):
            return run(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            if n.value not in ALLOWED_LITERALS:
                raise MeasureError(f"the formula uses {n.value:g}, which is not traced to any document")
            literals.append(n.value)
            return float(n.value), (0, 0)
        if isinstance(n, ast.Name):
            if n.id not in inputs:
                raise MeasureError(f"'{n.id}' has no value")
            v, u = inputs[n.id]
            if u not in UNITS:
                raise MeasureError(f"unknown unit '{u}'")
            k, d = UNITS[u]
            return float(v) * k, d
        if isinstance(n, ast.BinOp):
            (a, da), (b, db) = run(n.left), run(n.right)
            if isinstance(n.op, (ast.Add, ast.Sub)):
                if da != db:
                    raise MeasureError("the formula adds different kinds of measurement together")
                return (a + b if isinstance(n.op, ast.Add) else a - b), da
            if isinstance(n.op, ast.Mult):
                return a * b, (da[0] + db[0], da[1] + db[1])
            if isinstance(n.op, ast.Div):
                if b == 0:
                    raise MeasureError("the formula divides by zero")
                return a / b, (da[0] - db[0], da[1] - db[1])
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "ceil" and len(n.args) == 1:
            v, d = run(n.args[0])
            if d != (0, 0):
                raise MeasureError("only counts can be rounded up")
            return float(math.ceil(v - 1e-9)), d
        raise MeasureError("the formula is not simple arithmetic")

    if len(formula) > 400:
        raise MeasureError("the formula is too long")
    try:
        tree = ast.parse(formula.strip(), mode="eval")
    except (SyntaxError, ValueError):
        raise MeasureError("the formula could not be read")
    value, dim = run(tree)
    return {"value": value, "dim": dim, "literals": literals}


def quantity(formula, inputs, unit):
    """Evaluate and insist that the result is the kind of thing the BOQ unit measures."""
    r = evaluate(formula, inputs)
    if r["dim"] != BOQ_UNITS[unit]:
        raise MeasureError(f"the measurements do not multiply out to {UNIT_NAMES[unit]}")
    if not math.isfinite(r["value"]) or r["value"] <= 0:
        raise MeasureError("the result is not a positive quantity")
    if unit == "EA" and abs(r["value"] - round(r["value"])) > 1e-6:
        r["value"] = math.ceil(r["value"])
    r["value"] = round(r["value"], 3)
    return r


NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+"
UNIT_AFTER = re.compile(r"\s*(mm2|mm²|m2|m²|m3|m³|sq\.?\s?m|sq\.?\s?ft|mm|cm|kg|ft|in|m|\"|')(?![a-z0-9])", re.I)
_UN = {"mm²": "mm2", "m²": "m2", "m³": "m3", '"': "in", "'": "ft"}


def numbers_in(text):
    """All numbers in a quote as (value, stated unit or None), feet-inches and fractions included."""
    out = []
    t = text.replace("’", "'").replace("”", '"').replace("″", '"').replace("′", "'")
    for m in re.finditer(r"(\d+)\s*'\s*-?\s*(?:(\d+)(?:\s+(\d+)/(\d+))?|(\d+)/(\d+))?\s*\"?", t):
        inches = float(m[2] or 0) + (float(m[3]) / float(m[4]) if m[3] and float(m[4]) else 0)
        if m[5] and float(m[6]):
            inches += float(m[5]) / float(m[6])
        ft = float(m[1]) + inches / 12
        out += [(ft, "ft"), (ft * 12, "in")]
    for m in re.finditer(r"(?:(\d+)[\s-]+)?(\d+)/(\d+)\s*(?:\"|in\b)", t):
        if float(m[3]):
            out.append((float(m[1] or 0) + float(m[2]) / float(m[3]), "in"))
    for m in re.finditer(NUM, t):
        u = UNIT_AFTER.match(t, m.end())
        unit = None
        if u:
            unit = u[1].lower()
            unit = _UN.get(unit, "m2" if unit.startswith("sq") and unit.endswith("m") else
                           "ft2" if unit.startswith("sq") else unit)
        out.append((float(m[0].replace(",", "")), unit))
    return out


def value_supported(value, unit, quote):
    """Is this value, in this unit, actually printed in the quote? Returns (ok, reason)."""
    found = [(v, u) for v, u in numbers_in(quote) if abs(v - value) <= max(1e-6, abs(value) * 1e-4)]
    if not found:
        return False, f"{value:g} does not appear in the quoted text"
    if any(u == unit for _, u in found):
        return True, ""
    if unit == "ea":
        if any(u is None for _, u in found):
            return True, ""
        return False, f"{value:g} is a measurement in the text, not a count"
    if any(u is None for _, u in found):
        # Bare numbers on metric drawings are millimetres. 600 read as metres is a 1000x error.
        if unit == "m" and value >= 100:
            return False, f"{value:g} has no unit printed and is too large to be metres"
        if unit in ("m", "m2", "m3") and value == int(value):
            return False, f"{value:g} has no unit printed, so it may be a count rather than a measurement"
        if unit == "mm" and value < 1:
            return False, f"{value:g} has no unit printed and is too small to be millimetres"
        return True, ""
    return False, f"{value:g} is printed in {found[0][1]}, not {unit}"


_QU = r"(linear\s+met(?:er|re)s?|lin\.?\s?m|l\.?m\.?|m2|m²|sq\.?\s?m|m3|m³|cu\.?\s?m|met(?:er|re)s?|mm|m|feet|ft)?"
_STATED = [
    re.compile(rf"\ballow(?:ance)?(?:\s+(?:for|of|replacement|repair|the|a|an|approx\.?|approximately|minimum|min\.?))*\s+~?({NUM})\s*{_QU}(?![\w\"'%])", re.I),
    re.compile(rf"\(({NUM})\)()\s*total\b", re.I),
    re.compile(rf"(?<!max )(?<!max\. )\b(?:total\s+)?(?:qty|quantity)\.?\s*[:=]\s*({NUM})\s*{_QU}(?![\w\"'%])", re.I),
]


def stated_quantity(text):
    """A quantity the documents give outright: "allow for 7.5m for bidding purposes", "(4) TOTAL". Returns (value, unit, words)."""
    for p in _STATED:
        m = p.search(text)
        if m:
            v, u = float(m[1].replace(",", "")), re.sub(r"[\s.]", "", (m[2] or "").lower())
            unit = "ea" if not u else "mm" if u == "mm" else "m2" if u in ("m2", "m²", "sqm") else "m3" if u in ("m3", "m³", "cum") else "ft" if u in ("ft", "feet") else "m"
            if v > 0 and unit != "mm" and re.match(r"\s*(o\.?c|c/c|on cent)", text[m.end():], re.I) is None:
                return v, unit, m[0].strip()
    return None
