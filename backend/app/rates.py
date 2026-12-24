"""Unit rates come from your own priced estimates. Nothing here asks an AI for a price."""
import csv
import datetime as dt
import re
from pathlib import Path

import openpyxl
from rapidfuzz import fuzz

from . import embed
from .measure import boq_unit


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def parse_estimate(path):
    """Read priced lines from an estimate workbook in the house format."""
    wb = openpyxl.load_workbook(path, data_only=True)
    out, seen = [], set()
    for ws in wb:
        rows = list(ws.iter_rows(values_only=True))
        cols = head = None
        year = None
        for i, r in enumerate(rows[:30]):
            for v in r:
                if isinstance(v, dt.datetime) and year is None:
                    year = v.year
            h = {re.sub(r"\s+", " ", str(v)).strip().upper(): j for j, v in enumerate(r) if v}
            d = next((j for k, j in h.items() if k.startswith("DESCRIPTION")), None)
            t = next((j for k, j in h.items() if k.startswith("UNIT COST")), None)
            u = h.get("UNIT")
            if None not in (d, t, u):
                cols = (d, u, t, next((j for k, j in h.items() if k.startswith("UNIT LABO")), None))
                head = i
                break
        if not cols:
            continue
        for r in rows[head + 1:]:
            desc, unit, cost = r[cols[0]], boq_unit(r[cols[1]]), _num(r[cols[2]])
            if not desc or not unit or not cost or cost <= 0:
                continue
            desc = re.sub(r"\s+", " ", str(desc)).strip()
            key = (desc.lower(), unit, round(cost, 2))
            if key in seen:
                continue
            seen.add(key)
            lab = _num(r[cols[3]]) if cols[3] is not None else None
            lab = min(lab or 0, cost)
            out.append({"description": desc, "unit": unit, "labour": round(lab, 2), "material": round(cost - lab, 2),
                        "year": year, "source": Path(path).name})
    return out


STOP = {"new", "existing", "supply", "and", "install", "with", "w", "to", "the", "of", "for", "in", "at", "c/w", "per", "all", "a", "x", "mm"}


def _norm(s):
    return " ".join(t for t in re.findall(r"[a-z0-9.]+", s.lower()) if t not in STOP)


def sizes(text):
    """The sizes in a description. 100 mm pipe and 150 mm pipe are different things at different prices."""
    return {float(x) for x in re.findall(r"(?<![\w.])\d+(?:\.\d+)?(?=\s*(?:mm|x|\b))", text.lower()) if float(x) >= 5}


def safe_to_fill(description, best, found):
    """May this rate be filled in without asking? Only if the words and the sizes agree and past jobs do not disagree on the price."""
    if best["words"] < 82 or sizes(description) != sizes(best["description"]):
        return False
    same = [r["labour"] + r["material"] for r in found if _norm(r["description"]) == _norm(best["description"])]
    return max(same) <= 1.1 * min(same)


def match(description, unit, rates, limit=5):
    """Past rates in the same unit, best first, with a 0-100 likeness score. "words" is the likeness of the wording alone."""
    a = _norm(description)
    vec = embed.vectors([description] + [r["description"] for r in rates]) if rates else None
    near = {id(r): max(0, min(100, (float(vec[0] @ v) - .55) / .4 * 100)) for r, v in zip(rates, vec[1:])} if vec is not None else {}
    demo = bool(re.search(r"\b(remov|demol|dispos)", description.lower()))
    scored = []
    for r in rates:
        if r["unit"] != unit or not a:
            continue
        if bool(re.search(r"\b(remov|demol|dispos)", r["description"].lower())) != demo:
            continue  # taking a wall down is not the price of putting one up
        b = _norm(r["description"])
        s = .55 * fuzz.token_set_ratio(a, b) + .45 * fuzz.token_sort_ratio(a, b)
        both = .5 * s + .5 * near[id(r)] if near else s
        if both >= 45:
            scored.append((round(both), {**r, "words": round(s)}))
    scored.sort(key=lambda x: -x[0])
    return [{**r, "score": s} for s, r in scored[:limit]]


def parse_quantity_table(path):
    """Quantities the client or you already tabulated: any sheet with description, unit and quantity columns."""
    p = Path(path)
    if p.suffix.lower() == ".csv":
        with open(p, newline="", encoding="utf-8-sig", errors="replace") as f:
            sheets = [("CSV", [tuple(r) for r in csv.reader(f)])]
    else:
        wb = openpyxl.load_workbook(p, data_only=True)
        sheets = [(ws.title, list(ws.iter_rows(values_only=True))) for ws in wb]
    out = []
    for name, rows in sheets:
        for i, r in enumerate(rows):
            h = {re.sub(r"\s+", " ", str(v)).strip().upper(): j for j, v in enumerate(r) if v}
            pick = lambda *ks: next((j for k, j in h.items() if any(x in k for x in ks)), None)
            u = next((j for k, j in h.items() if k == "UNIT" or k.startswith("UNIT OF")), None)
            q, d = pick("QTY", "QUANTITY"), pick("DESCRIPTION", "CLASS OF LABOUR")
            if None in (u, q, d):
                continue
            if any("UNIT COST" in k or "WASTAGE" in k for k in h):
                break  # a priced estimate, not a quantity table
            ref, sub = pick("REF"), next((j for k, j in h.items() if k == "ITEM"), None)
            for n, row in enumerate(rows[i + 1:], i + 2):
                desc = str(row[d] or "").strip() if d < len(row) else ""
                if not desc or u >= len(row) or not row[u]:
                    continue
                unit = boq_unit(row[u])
                raw = row[q] if q < len(row) else None
                val = _num(raw)
                if val is None:
                    try:
                        val = float(str(raw).replace(",", "").strip())
                    except ValueError:
                        val = None
                label = str(row[sub]).strip() if sub is not None and row[sub] and not str(row[sub]).strip().isdigit() else ""
                refv = row[ref] if ref is not None else None
                refv = "" if isinstance(refv, dt.datetime) or refv is None else str(refv).strip()
                out.append({"description": f"{label}: {desc}" if label else desc, "unit": unit or "LS", "qty": val,
                            "raw_qty": "" if raw is None else str(raw), "raw_unit": str(row[u]), "ref": refv, "where": f"{name} row {n}"})
            break
    return out
