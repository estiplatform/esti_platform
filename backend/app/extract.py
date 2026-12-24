"""Reading PDFs. Everything here is deterministic: no AI is involved."""
import json
import re
import threading
from collections import OrderedDict
from pathlib import Path

import pymupdf

pymupdf.TOOLS.mupdf_display_errors(False)
LOCK = threading.RLock()  # MuPDF is not thread safe
_docs: "OrderedDict[str, pymupdf.Document]" = OrderedDict()

SHEET = re.compile(r"^[A-Z]{1,3}-?\d{1,3}(?:[.-]\d{1,3})?[A-Z]?$")
SCALE = re.compile(r"(?<![\d.])1\s*:\s*(\d{1,4})(?![\d:])")
SECTION = re.compile(r"(?:^|\n)\s*(?:SECTION|Section)\s+(\d{2})[ -]?(\d{2})[ -]?(\d{2}(?:\.\d{2})?)")
DISCIPLINES = {"A": "Architectural", "S": "Structural", "M": "Mechanical", "E": "Electrical", "C": "Civil",
               "P": "Plumbing", "L": "Landscape", "D": "Demolition", "G": "General", "T": "Security", "H": "Mechanical"}
FILE_DISCIPLINES = [("struct", "Structural"), ("arch", "Architectural"), ("mech", "Mechanical"), ("elec", "Electrical"),
                    ("civil", "Civil"), ("security", "Security"), ("sanitary", "Civil"), ("general", "General")]


def open_doc(path):
    with LOCK:
        p = str(path)
        if p in _docs:
            _docs.move_to_end(p)
            return _docs[p]
        d = pymupdf.open(p)
        _docs[p] = d
        while len(_docs) > 6:
            _docs.popitem(last=False)[1].close()
        return d


def close_docs():
    with LOCK:
        while _docs:
            _docs.popitem()[1].close()


def words(path, idx, ocr_file=None):
    """[(x0, y0, x1, y1, text, line)] in the page's displayed orientation, in points."""
    if ocr_file and Path(ocr_file).exists():
        return [tuple(w) for w in json.loads(Path(ocr_file).read_text("utf8"))]
    with LOCK:
        page = open_doc(path)[idx]
        m = page.rotation_matrix
        out = []
        for w in page.get_text("words"):
            r = pymupdf.Rect(w[:4]) * m
            r.normalize()
            out.append((round(r.x0, 1), round(r.y0, 1), round(r.x1, 1), round(r.y1, 1), w[4], w[5] * 10000 + w[6]))
        return out


def spans(path, idx):
    with LOCK:
        page = open_doc(path)[idx]
        m = page.rotation_matrix
        out = []
        for b in page.get_text("dict")["blocks"]:
            for l in b.get("lines", []):
                for s in l["spans"]:
                    if s["text"].strip():
                        r = pymupdf.Rect(s["bbox"]) * m
                        r.normalize()
                        out.append((r.x0, r.y0, r.x1, r.y1, s["size"], s["text"].strip()))
        return out


def page_size(path, idx):
    with LOCK:
        r = open_doc(path)[idx].rect
        return r.width, r.height


def render(path, idx, longest, clip=None, fmt="png"):
    with LOCK:
        page = open_doc(path)[idx]
        r = page.rect if clip is None else pymupdf.Rect(clip)
        z = min(longest / max(r.width, r.height), 6)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(z, z), clip=clip, alpha=False)
        return pix.tobytes("jpeg", jpg_quality=82) if fmt == "jpeg" else pix.tobytes("png")


def is_drawing(w, h):
    return max(w, h) >= 1180 and w > h


def lines(ws):
    out, cur, key = [], [], None
    for w in ws:
        if w[5] != key and cur:
            out.append(" ".join(cur))
            cur = []
        key = w[5]
        cur.append(w[4])
    if cur:
        out.append(" ".join(cur))
    return out


def title_block(sp, w, h):
    """Sheet number and title from the bottom-right corner, where every title block keeps them."""
    corner = [s for s in sp if s[0] > w * .8 and s[1] > h * .74]
    nums = [s for s in corner if SHEET.match(s[5]) and not re.match(r"^(R|REV)\d+$", s[5])]
    number = max(nums, key=lambda s: (round(s[4]), s[1]))[5] if nums else ""
    skip = re.compile(r"^(scale|date|drawn|designed|design|project|title|revision|checked|discipline|sheet|drawing|"
                      r"permit|p\.eng|no\.?|of|as indicated)\b", re.I)
    date = re.compile(r"\b(19|20)\d\d\b|project manager|administrat|approuv|dessin|conçu|submission|tender|soumission|approved|reviewed", re.I)
    text = [s for s in corner if not date.search(s[5]) and re.search(r"[A-Za-z]{4}", s[5]) and s[5] != number and not skip.match(s[5])
            and h * .77 < s[1] < h * .93]
    text = [s for s in text if s[1] > h * .845 and s[4] > 9.5] or [s for s in text if s[1] > h * .79]
    title = ""
    if text:
        big = max(round(s[4]) for s in text)
        picked = sorted((s for s in text if round(s[4]) >= big - 1), key=lambda s: s[1])
        title = " ".join(s[5] for s in picked[:3])
    return number, title.strip(" ,")


def discipline(sheet, filename):
    low = filename.lower()
    for k, v in FILE_DISCIPLINES:
        if k in low:
            return v
    return DISCIPLINES.get(sheet[:1], "Other") if sheet else "Other"


def scales(text):
    seen = []
    for m in SCALE.finditer(text):
        n = int(m[1])
        if 5 <= n <= 5000 and n not in seen:
            seen.append(n)
    return seen


def file_kind(name, first_text, drawing_share):
    low = name.lower()
    if re.search(r"amend|amd|addend|modification", low):
        return "amendment"
    if drawing_share > .5:
        return "drawings"
    if re.search(r"spec", low) or len(SECTION.findall(first_text)) >= 3:
        return "specification"
    if re.search(r"invitation|itt|itq|request for bid|rfb|tender", low) or "INVITATION TO TENDER" in first_text.upper():
        return "invitation"
    return "other"


def schedule_regions(ws):
    """Boxes around printed schedules and legends, so a tag listed there is not counted as an installed item."""
    out = []
    for w in ws:
        if w[4].upper().strip(":") not in ("SCHEDULE", "LEGEND", "SCHEDULES"):
            continue
        line = [v for v in ws if v[5] == w[5]]
        if len(line) > 8:  # a sentence that mentions a schedule, not a title
            continue
        x0, y0, x1, y1 = (min(v[0] for v in line), min(v[1] for v in line),
                          max(v[2] for v in line), max(v[3] for v in line))
        ht = max(4.0, w[3] - w[1])
        grew = True
        while grew:
            grew = False
            for v in ws:
                if v[0] >= x0 and v[2] <= x1 and v[1] >= y0 and v[3] <= y1:
                    continue
                near_x = v[0] < x1 + ht * 5 and v[2] > x0 - ht * 5
                near_y = v[1] < y1 + ht * 1.6 and v[3] > y0
                if near_x and near_y and (v[3] - v[1]) < ht * 2.5:
                    x0, y0, x1, y1 = min(x0, v[0]), min(y0, v[1]), max(x1, v[2]), max(y1, v[3])
                    grew = True
        out.append((x0, y0, x1, y1))
    return out


def find_tags(ws, tag):
    """Every place a tag is printed, split into (on the drawing, inside a schedule or legend)."""
    want = [t.upper() for t in tag.split()]
    if not want:
        return [], []
    size = {}
    for w in ws:
        size[w[5]] = size.get(w[5], 0) + 1
    hits = []
    for i in range(len(ws) - len(want) + 1):
        if size[ws[i][5]] > len(want) + 2:
            continue  # a product code inside a sentence is not a label on the plan
        if all(ws[i + k][4].upper().strip(".,;:()") == want[k] for k in range(len(want))):
            g = ws[i:i + len(want)]
            hits.append([min(v[0] for v in g), min(v[1] for v in g), max(v[2] for v in g), max(v[3] for v in g)])
    regions = schedule_regions(ws)
    inside = lambda r: any(a <= (r[0] + r[2]) / 2 <= c and b <= (r[1] + r[3]) / 2 <= d for a, b, c, d in regions)
    return [r for r in hits if not inside(r)], [r for r in hits if inside(r)]


_FOLD = str.maketrans({"×": "X", "–": "-", "—": "-", "’": "'", "‘": "'", "”": '"', "“": '"', "″": '"', "′": "'",
                       "Ø": "O", "ø": "O"})


def fold(s):
    return re.sub(r"\s+", "", s.upper().translate(_FOLD))


def find_quote(ws, quote):
    """Boxes of the words that make up a quote, or None if the document does not say it.

    Whitespace is ignored but the match must start and end on whole words, so "600"
    is never found inside "16000".
    """
    q = fold(quote).strip(".,;:")
    if not q:
        return None
    text, starts, ends = "", {}, {}
    for i, w in enumerate(ws):
        t = fold(w[4])
        if not t:
            continue
        starts[len(text)] = i
        text += t
        ends[len(text)] = i
        core = t.rstrip(".,;:)")
        if core and core != t:
            ends.setdefault(len(text) - len(t) + len(core), i)
        lead = t.lstrip("(")
        if lead and lead != t:
            starts.setdefault(len(text) - len(lead), i)
    pos = text.find(q)
    while pos != -1:
        if pos in starts and pos + len(q) in ends:
            by_line = {}
            for w in ws[starts[pos]:ends[pos + len(q)] + 1]:
                b = by_line.setdefault(w[5], [w[0], w[1], w[2], w[3]])
                b[0], b[1], b[2], b[3] = min(b[0], w[0]), min(b[1], w[1]), max(b[2], w[2]), max(b[3], w[3])
            return list(by_line.values())
        pos = text.find(q, pos + 1)
    return None


_ocr = None
OCR_LOCK = threading.Lock()


def ocr(path, idx, out_file, fine=False):
    """Read a scanned sheet locally with RapidOCR, in overlapping tiles so small text survives.

    fine: smaller tiles, each also read turned on its side, for dimensions written up the page. About a minute a sheet.
    """
    global _ocr
    import numpy as np
    with OCR_LOCK:
        if _ocr is None:
            from rapidocr import RapidOCR
            _ocr = RapidOCR(params={"Global.log_level": "error"})
        w, h = page_size(path, idx)
        nx, ny, pad = (4, 3, 20) if fine and w < 1500 else (4, 3, 60) if fine else (3, 2, 60)
        near = (12 * w / 2400, 6 * w / 2400) if w < 1500 else (12, 6)
        found, centres, line = [], [], 0
        for i in range(nx):
            for j in range(ny):
                clip = (max(0, w * i / nx - pad), max(0, h * j / ny - pad),
                        min(w, w * (i + 1) / nx + pad), min(h, h * (j + 1) / ny + pad))
                with LOCK:
                    z = 1900 / max(clip[2] - clip[0], clip[3] - clip[1])
                    pix = open_doc(path)[idx].get_pixmap(matrix=pymupdf.Matrix(z, z), clip=clip, alpha=False)
                    img = np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w, pix.n)[:, :, :3].copy()
                reads = []
                for turned in (False, True) if fine else (False,):
                    r = _ocr(np.rot90(img, -1).copy() if turned else img)
                    for box, txt, score in zip(*((r.boxes, r.txts, r.scores) if r.boxes is not None else ((), (), ()))):
                        wide, tall = max(p[0] for p in box) - min(p[0] for p in box), max(p[1] for p in box) - min(p[1] for p in box)
                        # Each direction is trusted only for the text that runs along it.
                        if score < .75 or not txt.strip() or (fine and (wide < 1.2 * tall if turned else tall > 1.5 * wide)):
                            continue
                        reads.append(([(p[1], pix.h - p[0]) for p in box] if turned else box, txt, turned))
                for box, txt, turned in reads:
                    x0, x1 = min(p[0] for p in box) / z + clip[0], max(p[0] for p in box) / z + clip[0]
                    y0, y1 = min(p[1] for p in box) / z + clip[1], max(p[1] for p in box) / z + clip[1]
                    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
                    if any(abs(a - cx) < near[0] and abs(b - cy) < near[1] for a, b in centres):
                        continue  # same text seen in the neighbouring tile
                    centres.append((cx, cy))
                    line += 1
                    parts = txt.split()
                    total, at = sum(len(p) for p in parts) + len(parts) - 1, 0
                    for p in parts:
                        if turned:  # reads from the bottom up
                            found.append((round(float(x0), 1), round(float(y1 - (y1 - y0) * (at + len(p)) / total), 1),
                                          round(float(x1), 1), round(float(y1 - (y1 - y0) * at / total), 1), p, line))
                            at += len(p) + 1
                            continue
                        found.append((round(float(x0 + (x1 - x0) * at / total), 1), round(float(y0), 1),
                                      round(float(x0 + (x1 - x0) * (at + len(p)) / total), 1), round(float(y1), 1), p, line))
                        at += len(p) + 1
    Path(out_file).parent.mkdir(parents=True, exist_ok=True)
    Path(out_file).write_text(json.dumps(found), "utf8")
    return found


# ---- A sheet as numbered notes ----
DIM = re.compile(r"^[\[(]?(?:\d[\d,]*(?:\.\d+)?|\d+'\s*-?\s*[\d /]*\"?|[\d /-]+\")\s*(?:mm|m|cm)?[\])]?\.?$", re.I)
LENGTH = re.compile(r"^(?:(\d{1,3}(?:,\d{3})+|\d{3,6})\s*(?:mm)?|(\d{1,3}\.\d{3})\s*m?|(\d{1,3}(?:\.\d+)?)\s*m)$", re.I)


def printed_lengths(ws):
    """Dimensions printed on a sheet, in metres. Only forms with one possible meaning: 5,639 and 5639 are millimetres, 5.639 is metres."""
    out = []
    for n in notes(ws).values():
        m = LENGTH.match(n["text"].strip()) if n["kind"] == "dimension" else None
        v = (float(m[1].replace(",", "")) / 1000 if m[1] else float(m[2] or m[3])) if m else 0
        if v >= .3 and not (m[1] and re.fullmatch(r"(?:19|20)\d\d", m[1])):
            out.append({"text": n["text"], "metres": round(v, 3), "box": n["boxes"][0]})
    return out


LABEL = re.compile(r"^(?=.*[A-Z])(?=.*\d)[A-Z]{1,4}-?\d{1,3}[A-Z]?$|^\d{2,3}[A-Z]$")


def notes(ws, boilerplate=frozenset()):
    """Break a sheet into numbered notes: paragraphs, schedule rows, and bare dimensions.

    The AI refers to these by number, so it never has to retype (or misremember) what a drawing says.
    """
    regions = schedule_regions(ws)
    lines_, rows_ = {}, []
    for w in ws:
        cx, cy = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
        r = next((k for k, a in enumerate(regions) if a[0] <= cx <= a[2] and a[1] <= cy <= a[3]), None)
        if r is None:
            lines_.setdefault(w[5], []).append(w)
        else:
            row = next((x for x in rows_ if x["r"] == r and abs(x["y"] - cy) < (w[3] - w[1]) * .5), None)
            if row:
                row["w"].append(w)
            else:
                rows_.append({"r": r, "y": cy, "w": [w]})
    box = lambda g: [min(w[0] for w in g), min(w[1] for w in g), max(w[2] for w in g), max(w[3] for w in g)]
    out, dims, open_ = [], [], []
    for g in sorted(lines_.values(), key=lambda g: (min(w[1] for w in g), g[0][0])):
        text, b = " ".join(w[4] for w in g).strip(), box(g)
        if not text or fold(text) in boilerplate:
            continue
        if DIM.match(text):
            dims.append({"text": text, "boxes": [b], "kind": "dimension"})
            continue
        h = b[3] - b[1]
        home = None
        for n in reversed(open_[-60:]):
            l = n["last"]
            lh = l[3] - l[1]
            if abs(h - lh) < .25 * max(h, lh) and -.5 * h < b[1] - l[3] < .8 * h and \
                    (abs(b[0] - l[0]) < h * 1.5 or abs((b[0] + b[2]) - (l[0] + l[2])) < h * 2):
                home = n
                break
        if home and len(home["text"]) < 700 and not re.match(r"^\(?\d{1,2}[.)]\s", text):
            home["text"] += " " + text
            home["boxes"].append(b)
            home["last"] = b
        else:
            n = {"text": text, "boxes": [b], "kind": "note", "last": b}
            open_.append(n)
            out.append(n)
    for x in rows_:
        g = sorted(x["w"], key=lambda w: w[0])
        text, prev = "", None
        for w in g:
            text += ("" if prev is None else " | " if w[0] - prev > (w[3] - w[1]) * 1.2 else " ") + w[4]
            prev = w[2]
        out.append({"text": text, "boxes": [box(g)], "kind": "schedule", "y": x["y"], "r": x["r"]})
    paras = [n for n in out if n["kind"] == "note" and re.search(r"[A-Za-z]{3}", n["text"])]
    scheds = sorted((n for n in out if n["kind"] == "schedule"), key=lambda n: (n["r"], n["y"]))
    titles = {}
    for n in scheds:  # a row such as "F1 | 600 | 600" only makes sense under its title and headings
        if len(titles.setdefault(n["r"], [])) < 2:
            titles[n["r"]].append(n["text"])
    res = {}
    for pre, group in (("n", paras), ("r", scheds), ("d", dims)):
        for i, n in enumerate(group, 1):
            res[f"{pre}{i}"] = {"text": n["text"], "boxes": n["boxes"], "kind": n["kind"],
                                "title": " ".join(titles[n["r"]]) if "r" in n else ""}
    return res


def label_counts(ws):
    """Short marks such as F1, W3 or 137A, with how often each is printed outside schedules."""
    seen = {}
    for w in ws:
        t = w[4].upper().strip(".,;:()")
        if LABEL.match(t):
            seen[t] = seen.get(t, 0) + 1
    out = {}
    for t in seen:
        on, listed = find_tags(ws, t)
        if on:
            out[t] = (len(on), len(listed))
    return out
