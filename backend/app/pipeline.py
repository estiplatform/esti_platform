import re
import shutil
import threading
import zipfile
from pathlib import Path

from . import ai, extract, prompts, rates, revisions, schedules, tidy
from .store import DATA, db, insert, one, rows, settings, update
from .verify import DIVISIONS, apply_stated, drop_echoes, flag_repeats, verify

READABLE = {".pdf", ".xlsx", ".xlsm", ".csv", ".docx", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}
ZIP_LIMIT = 4 * 1024 ** 3
jobs = {}  # project id -> progress
_jl = threading.Lock()


class Busy(RuntimeError):
    pass


def job(pid, kind, total, fn):
    with _jl:
        if jobs.get(pid, {}).get("running"):
            raise Busy("This project is already being worked on")
        j = jobs[pid] = {"kind": kind, "running": True, "done": 0, "total": total, "message": "", "error": "", "stop": False}

    def run():
        try:
            fn(j)
        except Exception as e:  # report to the screen rather than dying silently
            j["error"] = str(e)[:400] or type(e).__name__
        finally:
            j["running"] = False
    threading.Thread(target=run, daemon=True).start()
    return j


def folder(pid):
    p = DATA / "projects" / str(pid)
    p.mkdir(parents=True, exist_ok=True)
    return p


def safe_rel(name):
    parts = [re.sub(r'[<>:"|?*\x00-\x1f]', "_", x).strip(" .") for x in name.replace("\\", "/").split("/")]
    parts = [x for x in parts if x and x not in (".", "..")]
    return "/".join(parts)[-200:].lstrip("/") or "file"


def add_file(pid, path, name):
    path = Path(path)
    if path.suffix.lower() == ".zip":
        base, used = folder(pid) / ("zip_" + safe_rel(path.stem)), 0
        with zipfile.ZipFile(path) as z:
            for n, info in enumerate(z.infolist()):
                if info.is_dir() or "__MACOSX" in info.filename:
                    continue
                used += info.file_size
                if used > ZIP_LIMIT or n > 5000:
                    raise ValueError("The zip file is too large to unpack")
                rel = safe_rel(info.filename)
                if Path(rel).suffix.lower() == ".zip":
                    continue
                out = base / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as src, open(out, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                add_file(pid, out, rel)
        return
    if one("select id from files where project_id=? and name=?", pid, name):
        return
    ext = path.suffix.lower()
    note = "" if ext in READABLE else ("CAD files cannot be read yet. Export this drawing to PDF and add it again."
                                       if ext in (".dwg", ".dxf", ".rvt") else "This file type is not read")
    insert("files", project_id=pid, path=str(path), name=name, kind="new" if not note else "unread", note=note)


def fine_path(page):
    return DATA / "ocr" / f"{page['file_id']}_{page['idx']}_fine.json"


def ocr_path(page):
    fine = fine_path(page)
    return fine if fine.exists() else DATA / "ocr" / f"{page['file_id']}_{page['idx']}.json"


def read_finely(page):
    """Read a scan again in small tiles, both ways up, before anything is taken off it. Done once per sheet."""
    ws = extract.ocr(page_file(page)["path"], page["idx"], fine_path(page), fine=True)
    text = "\n".join(extract.lines(ws))
    update("pages", page["id"], text=text, scales=extract.scales(text))
    return one("select * from pages where id=?", page["id"])


def settle(pid):
    """Everything the documents settle without an AI: which sheets count, the client's price table, and footing schedules."""
    revisions.refresh(pid)
    for f in rows("select * from files where project_id=? and kind='quantities'", pid):
        # A price table is the client's own list of the work. Other tables may be somebody's take-off, so those wait to be asked for.
        if re.search(r"pric|bid form|schedule of quantities", f["name"], re.I):
            import_table(f)
    schedules.refresh(pid, page_words)
    tidy.refresh(pid)
    refresh_repeats(pid)


def import_table(f):
    if one("select id from items where project_id=? and source='table' and ref like ?", f["project_id"], f"%[{f['id']}]"):
        return None
    got = rates.parse_quantity_table(f["path"])
    for r in got:
        d = re.match(r"(\d\d) \d\d", r["ref"])
        div = d[1] if d and d[1] in DIVISIONS else "33" if re.search(r"\bpipe|sewer|existing lines", r["description"], re.I) else "01"
        ok = r["qty"] is not None and r["qty"] > 0 and r["raw_unit"].upper() != "LOT"
        insert("items", project_id=f["project_id"], division=div, description=r["description"][:300], unit=r["unit"], qty=r["qty"] if ok else None,
               status="confirmed" if ok else "scope", source="table", ref=f"{r['ref'][:60]} [{f['id']}]".strip(), waste=0,
               reasons=[f"From {f['name'].split('/')[-1]}, {r['where']}" + ("" if ok else f". It lists the quantity as “{r['raw_qty']}”")])
    return len(got)


def page_file(page):
    return one("select * from files where id=?", page["file_id"])


def page_words(page):
    return extract.words(page_file(page)["path"], page["idx"], ocr_path(page) if page["src"] == "ocr" else None)


def read_files(pid):
    return job(pid, "reading", 0, lambda j: read_all(pid, j))


def read_all(pid, j):
    try:
        _read_all(pid, j)
    finally:
        settle(pid)


def _read_all(pid, j):
    todo = rows("select * from files where project_id=? and kind='new'", pid)
    j.update(kind="reading", done=0, total=len(todo))
    for f in todo:
        j["message"] = f["name"]
        try:
            read_one(pid, f, j)
        except Exception as e:
            update("files", f["id"], kind="unread", note=f"Could not be opened: {str(e)[:120]}")
        j["done"] += 1
    scans = rows("select * from pages where project_id=? and drawing=1 and src='none'", pid)
    j.update(kind="ocr", done=0, total=len(scans))
    for p in scans:
        if j["stop"]:
            return
        f = page_file(p)
        j["message"] = f"{f['name']}, page {p['idx'] + 1}"
        ws = extract.ocr(f["path"], p["idx"], ocr_path(p))
        text = "\n".join(extract.lines(ws))
        lines = {}
        for w in ws:
            lines.setdefault(w[5], []).append(w)
        sp = [(g[0][0], g[0][1], g[-1][2], g[-1][3], g[0][3] - g[0][1], " ".join(w[4] for w in g)) for g in lines.values()]
        no, title = extract.title_block(sp, p["w"], p["h"])
        update("pages", p["id"], src="ocr" if len(ws) > 10 else "none", text=text, sheet=no, title=title,
               discipline=extract.discipline(no, f["name"]), scales=extract.scales(text))
        j["done"] += 1


def read_one(pid, f, j):
    path, ext = f["path"], Path(f["path"]).suffix.lower()
    if ext in (".xlsx", ".xlsm", ".csv"):
        if ext != ".csv" and rates.parse_estimate(path):
            update("files", f["id"], kind="past estimate", note="Has unit rates you can add to your price list")
            return
        n = len(rates.parse_quantity_table(path))
        update("files", f["id"], kind="quantities" if n else "other", note=f"{n} lines of quantities found" if n else "")
        return
    if ext == ".docx":
        import docx
        d = docx.Document(path)
        text = "\n".join([p.text for p in d.paragraphs] + [" | ".join(c.text for c in r.cells) for t in d.tables for r in t.rows])
        insert("pages", project_id=pid, file_id=f["id"], idx=0, drawing=0, text=text, src="docx", w=0, h=0)
        update("files", f["id"], kind=extract.file_kind(f["name"], text, 0), pages=1)
        return
    if ext != ".pdf":
        with extract.LOCK:
            doc = extract.pymupdf.open(path)
            pdf = doc.convert_to_pdf()
        path = str(folder(pid) / f"image_{f['id']}.pdf")
        Path(path).write_bytes(pdf)
        update("files", f["id"], path=path)
    with extract.LOCK:
        doc = extract.open_doc(path)
        if doc.needs_pass:
            raise ValueError("the PDF is locked with a password")
        n = len(doc)
    first, drawn, batch = "", 0, []
    for i in range(n):
        if i % 100 == 0 and n > 100:
            j["message"] = f"{f['name']}, page {i + 1} of {n}"
        w, h = extract.page_size(path, i)
        with extract.LOCK:
            text = extract.open_doc(path)[i].get_text()
        # Some packages carry sheets shrunk to letter paper: landscape, scanned, in a file named as drawings.
        d = extract.is_drawing(w, h) or (w > h and len(text.split()) < 30 and bool(re.search(r"draw|dwg", f["name"], re.I)))
        no = title = ""
        if d:
            no, title = extract.title_block(extract.spans(path, i), w, h)
            if w < 1500 and not no and len(text.split()) >= 30:
                d, title = False, ""  # a landscape form in a specification, not a sheet
        drawn += d
        if len(first) < 60000:
            first += text
        batch.append(dict(project_id=pid, file_id=f["id"], idx=i, drawing=int(d), sheet=no, title=title,
                          discipline=extract.discipline(no, f["name"]) if d else "", scales=extract.scales(text) if d else [],
                          text=text, src="text" if len(text.split()) >= 30 else "none", w=w, h=h))
    db().execute("begin")
    for b in batch:
        insert("pages", **b)
    db().execute("commit")
    update("files", f["id"], pages=n, kind=extract.file_kind(f["name"], first, drawn / max(n, 1)))


# ---- AI steps ----
_boiler = {}


def boilerplate(file_id):
    """Text repeated on most sheets of a set is the title block, not work."""
    if file_id not in _boiler:
        texts = [r["text"] for r in rows("select text from pages where file_id=? and drawing=1 and src!='ocr'", file_id)]
        seen = {}
        for t in texts:
            for l in {extract.fold(x) for x in t.split("\n")}:
                seen[l] = seen.get(l, 0) + 1
        _boiler[file_id] = frozenset(l for l, n in seen.items() if len(texts) >= 4 and n >= .6 * len(texts))
    return _boiler[file_id]


class Lookup:
    """Resolves the AI's references: "n4" on the sheet itself, "A2.1:n4" on a related sheet."""

    def __init__(self, page):
        self.page, self._cache = page, {}

    def sheet(self, no):
        no = no or self.page["sheet"]
        if no not in self._cache:
            p = self.page if no == self.page["sheet"] else one(
                "select * from pages where project_id=? and drawing=1 and src!='none' and standing='current' and sheet=? order by file_id=? desc, id", self.page["project_id"], no, self.page["file_id"])
            ws = page_words(p) if p else []
            self._cache[no] = (p, ws, extract.notes(ws, boilerplate(p["file_id"]))) if p else None
        return self._cache[no]

    def __call__(self, ref):
        no, _, nid = ref.strip().strip("[]").rpartition(":")
        got = self.sheet(no)
        n = got and got[2].get(nid.strip().lower())
        return (got[0], n) if n else None

    def tags(self, ref, tag):
        got = self.sheet(ref.rpartition(":")[0]) or self.sheet("")
        return got[0], *extract.find_tags(got[1], tag)


def _companions(page, limit):
    """Schedules, legends and sections of the same discipline: that is where sizes and heights live."""
    others = rows("""select id,sheet,title,text from pages where project_id=? and drawing=1 and standing='current' and id!=? and discipline=? and sheet not in ('',?) and src!='none'""",
                  page["project_id"], page["id"], page["discipline"], page["sheet"])

    def score(o):
        t = (o["title"] or "").upper()
        return (4 if "SCHEDULE" in t else 0) + (3 if "ASSEMBL" in t or "LEGEND" in t else 0) + (2 if "SECTION" in t else 0) \
            + (1 if "SCHEDULE" in o["text"].upper() else 0)
    return [o for o in sorted(others, key=score, reverse=True)[:limit] if score(o)]


def _clip(pairs, limit):
    out, used = [], 0
    for i, t in pairs:
        t = t[:500]
        used += len(t) + 6
        if used > limit:
            break
        out.append((i, t))
    return out


class Stopped(Exception):
    pass


def _measure_one(raw, item, page, look, labels, cfg):
    """Small models find work well but skip the measuring. Ask again about this one item, with only its own lines."""
    cited = [(str(r), look(str(r))) for r in (raw.get("evidence") or [])[:6]]
    lines = {r: g[1] for r, g in cited if g}
    own = {k: v[0] for k, v in labels.items() if re.search(rf"(?<![A-Z0-9]){re.escape(k)}(?![A-Z0-9])", item["description"] + " " + " ".join(n["text"] for n in lines.values()), re.I)}
    if not own and not any(re.search(r"\d", n["text"]) for n in lines.values()):
        return item
    ask = f"Item: {item['description']}\nUnit: {item['unit']}\n\nLINES\n" + "\n".join(f"{r}: {(n['title'] + ' / ') if n.get('title') else ''}{n['text']}" for r, n in lines.items())
    if own:
        ask += "\n\nCOUNTED LABELS\n" + ", ".join(f"{k}: {n}" for k, n in own.items())
    try:
        got, _ = ai.ask(cfg, prompts.QUANTITY_SYSTEM, ask, [], prompts.QUANTITY_SCHEMA)
    except (ai.BadReply, ai.AIUnavailable):
        return item
    if not got.get("inputs") or not got.get("formula"):
        return item
    better, _ = verify({**raw, "inputs": got["inputs"], "formula": got["formula"]}, page, look)
    return better if better and better["qty"] is not None else item


def take_off_page(page, cfg, brief, j):
    look = Lookup(page)
    _, ws, ns = look.sheet("")
    text = [(i, n["text"]) for i, n in ns.items() if n["kind"] != "dimension"]
    dims = [(i, n["text"]) for i, n in ns.items() if n["kind"] == "dimension"]
    labels = extract.label_counts(ws)
    local = ai.is_local(cfg)
    if local:
        # A small model loses the thread on a full sheet, so give it a handful of notes at a time, with the schedules.
        sched = _clip([p for p in text if p[0][0] == "r"], 1800)
        plain = [p for p in text if p[0][0] == "n" and (len(p[1]) > 14 or not labels.get(p[1]))]
        chunks, cur, size = [], [], 0
        for p in _clip(plain, 24000):
            if cur and size + len(p[1]) > 2200:
                chunks.append(cur)
                cur, size = [], 0
            cur.append(p)
            size += len(p[1])
        if cur:
            chunks.append(cur)
        asks = [(prompts.takeoff_prompt(page, c + sched, dict(list(labels.items())[:40]), [], brief), []) for c in chunks or [[]]]
    else:
        f, w, h = page_file(page), page["w"], page["h"]
        images = [extract.render(f["path"], page["idx"], 2400, fmt="jpeg")]
        images += [extract.render(f["path"], page["idx"], 1800, clip=(w * a, h * b, w * (a + .52), h * (b + .52)), fmt="jpeg")
                   for a in (0, .48) for b in (0, .48)]
        comp = [(o["sheet"], o["title"], _clip([(i, n["text"]) for i, n in look.sheet(o["sheet"])[2].items() if n["kind"] != "dimension"], 12000))
                for o in _companions(page, 3) if look.sheet(o["sheet"])]
        asks = [(prompts.takeoff_prompt(page, _clip(text, 60000) + dims[:300], labels, comp, brief), images)]

    good, bad, queries, model, failed = [], [], [], "", None
    if local and re.search(r"GENERAL NOTES|LEGEND|COVER|INDEX|DRAWING LIST|ABBREVIATION", page["title"].upper()):
        asks, model = [], "code/stated quantities only"
        queries.append({"question": "This is a notes sheet. Esti only looked for quantities it states outright. Read it for anything else to price.",
                        "why": "The model on this computer is too slow and too weak for long notes. An online model reads them in full"})
    title = j["message"]
    for part, (prompt, images) in enumerate(asks, 1):
        if j["stop"]:
            raise Stopped()
        if len(asks) > 1:
            j["message"] = f"{title}, part {part} of {len(asks)}"
        try:
            data, model = ai.ask(cfg, prompts.TAKEOFF_SYSTEM, prompt, images, prompts.TAKEOFF_SCHEMA)
        except ai.BadReply as e:
            failed = e
            continue
        queries += [q for q in data.get("queries") or [] if isinstance(q, dict) and q.get("question")]
        for raw in (data.get("items") or [])[:200]:
            if not isinstance(raw, dict):
                continue
            item, why = verify(raw, page, look)
            if item and local and item["qty"] is None:
                item = _measure_one(raw, item, page, look, labels, cfg)
            if not item:
                bad.append({"description": str(raw.get("description"))[:200], "why": why})
            elif not any(g["description"].lower() == item["description"].lower() for g in good):
                good.append(item)
    if not model:
        raise failed or ai.BadReply("Nothing readable came back")
    good = drop_echoes(apply_stated(good, page, ns))
    if failed:
        queries.insert(0, {"question": "Part of this drawing could not be read. Look it over by hand, or read it again.", "why": str(failed)})
    bad = list({(b["description"].lower(), b["why"]): b for b in bad}.values())
    return good, bad, queries, model


def plain(t):
    """Take the internal note numbers out of text people will read."""
    ref = r"(?:[A-Z]{1,3}[\d.-]+:)?[nrd]\d{1,3}\b"
    t = re.sub(rf"\s*[(\[](?:notes?|rows?|see|per)?\s*{ref}(?:\s*(?:,|and|&)\s*{ref})*[)\]]", "", str(t or ""))
    return re.sub(rf"\b(?:notes?\s+)?{ref}(?:\s*(?:,|and|&)\s*{ref})*", "a note on the sheet", t)[:500]


def default_waste(unit):
    return .1 if unit in ("M", "SM", "CM") else 0


def take_off(pid, page_ids):
    pages = [p for p in (one("select * from pages where id=? and project_id=? and drawing=1", i, pid) for i in page_ids) if p and p["standing"] == "current"]
    if not pages:
        raise ValueError("Those sheets were replaced or are extra copies. Take off the latest version instead.")

    def run(j):
        cfg, brief = settings(), one("select brief from projects where id=?", pid)["brief"]
        for p in pages:
            update("pages", p["id"], state="queued")
        try:
            for p in pages:
                if j["stop"]:
                    return
                j["message"] = f"{p['sheet'] or 'Page ' + str(p['idx'] + 1)} {p['title']}"
                update("pages", p["id"], state="reading", error="")
                if p["src"] == "none":
                    update("pages", p["id"], state="failed", error="No text could be read from this sheet. Measure it by hand.")
                    j["done"] += 1
                    continue
                if p["src"] == "ocr" and not fine_path(p).exists():
                    title, j["message"] = j["message"], j["message"] + ", reading the small print on this scan (about a minute)"
                    p = read_finely(p)
                    j["message"] = title
                try:
                    good, bad, qs, model = take_off_page(p, cfg, brief, j)
                except Stopped:
                    return
                except ai.BadReply as e:
                    update("pages", p["id"], state="failed", error=f"The AI's answer for this sheet could not be used. Try it again. ({e})")
                    j["done"] += 1
                    continue
                except ai.AIUnavailable as e:
                    update("pages", p["id"], state="failed", error=str(e))
                    raise
                # Reading a sheet again replaces the AI's earlier lines, but never anything a person has checked.
                db().execute("delete from queries where project_id=? and page_id=? and answer='' and done=0", (pid, p["id"]))
                db().execute("delete from items where page_id=? and source='ai' and reviewed=0", (p["id"],))
                kept = {r["description"].lower() for r in rows("select description from items where page_id=? and reviewed=1", p["id"])}
                marks = {m[1] for r in rows("select description from live_items where project_id=? and source='schedule' and qty is not null", pid) if (m := re.search(r"footing (\S+),", r["description"]))}
                for it in good:
                    if it["description"].lower() in kept:
                        continue
                    if it["division"] == "03" and it["unit"] in ("CM", "EA") and marks & set(re.findall(r"[A-Z]{1,4}-?\d{1,2}[A-Z]?", it["description"].upper())):
                        bad.append({"description": it["description"], "why": "Already counted from the footing schedule"})
                        continue
                    iid = insert("items", project_id=pid, page_id=p["id"], source="ai", ref=p["sheet"], waste=0 if it["formula"] == "stated_quantity" else default_waste(it["unit"]), **it)
                    if it["status"] == "scope" and it["qty"] is None:
                        insert("queries", project_id=pid, item_id=iid, page_id=p["id"],
                               question=f"What is the quantity of “{it['description']}”?", why=". ".join(it["reasons"]))
                for q in qs[:6]:
                    insert("queries", project_id=pid, page_id=p["id"], question=plain(q["question"]), why=plain(q.get("why")))
                update("pages", p["id"], state="done", read_by=model, rejected=bad)
                j["done"] += 1
            tidy.refresh(pid)
            refresh_repeats(pid)
        finally:
            db().execute("update pages set state='' where project_id=? and state in ('queued','reading')", (pid,))
    return job(pid, "takeoff", len(pages), run)


def refresh_repeats(pid):
    its = rows("select id,page_id,unit,division,description from live_items where project_id=? and page_id is not null order by id", pid)
    rep = flag_repeats(its)
    for i in its:
        update("items", i["id"], repeat_of=rep.get(i["id"]))


def make_brief(pid):
    def run(j):
        cfg = settings()
        limit = 14000 if ai.is_local(cfg) else 150000
        ps = rows("""select p.*, f.name fname from pages p join files f on f.id=p.file_id where p.project_id=? and p.drawing=0
                     and p.standing='current' and f.kind in ('invitation','amendment') order by f.kind='amendment' desc, p.file_id, p.idx""", pid)
        if not ps:
            raise ValueError("No invitation to tender was found in this package")
        key = re.compile(r"closing|site visit|bid security|completion|enquir|mandatory|insurance|scope|clearance|solicitation", re.I)
        inv = [p for p in ps if p["idx"] < 6 or len(key.findall(p["text"])) >= 4]
        chunks, used, by_no = [], 0, {}
        for n, p in enumerate(inv, 1):
            if used > limit:
                break
            by_no[n] = p
            chunks.append(f"--- PAGE {n} ({p['fname']}) ---\n{p['text'][:6000]}")
            used += len(chunks[-1])
        data, _ = ai.ask(cfg, prompts.BRIEF_SYSTEM, "\n".join(chunks)[:limit + 6000], [], prompts.BRIEF_SCHEMA)
        db().execute("delete from facts where project_id=?", (pid,))
        found = [f for f in (data.get("facts") or [])[:40] if isinstance(f, dict) and f.get("label") and f.get("value")]
        # One line of text used for several labels is a sign of padding. Keep the plainest label for it.
        owner = {}
        for f in found:
            q = extract.fold(str(f.get("quote") or ""))
            if q not in owner or f["label"] == "Project":
                owner[q] = f
        for f in owner.values():
            q = str(f.get("quote") or "")
            first = by_no.get(f.get("page"))
            for p in ([first] if first else []) + [p for p in by_no.values() if p is not first]:
                boxes = extract.find_quote(page_words(p), q) if len(q) > 3 and p["src"] == "text" else None
                if boxes:
                    insert("facts", project_id=pid, label=str(f["label"])[:60], value=str(f["value"])[:600], quote=q, page_id=p["id"], boxes=boxes)
                    break
        j["done"] = 1
    return job(pid, "brief", 1, run)
