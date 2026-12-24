"""Works out which copy of each sheet counts. The latest one is used, and no sheet is ever counted twice.

current      the copy to take off
superseded   an earlier version of a sheet that has been reissued
duplicate    another copy of the same version
"""
import re

from rapidfuzz import fuzz

from .store import db, insert, one, rows, update

_REV = re.compile(r"(?:^|[^a-z])rev(?:ision)?[ ._-]*(\d{1,2}|[a-z])(?![a-z0-9])", re.I)
_AMD = re.compile(r"(?:addend(?:um|a)|amendment|amend|amd)[ ._-]*(?:no\.?)?[ ._#-]*0*(\d{1,2})(?!\d)", re.I)


def sheet_key(no):
    """M01 and a scan misread as MO1 are the same sheet."""
    return re.sub(r"(?<=[A-Z])O(?=[\d.])", "0", re.sub(r"[\s-]", "", no.upper()))


def rank(name):
    """How recent a file is, from its name: (addendum number, revision). Higher is newer."""
    base = name.split("/")[-1]
    a, r = _AMD.search(base), _REV.search(base)
    rev = 0 if not r else int(r[1]) if r[1].isdigit() else ord(r[1].upper()) - 64
    return (int(a[1]) if a else 0, rev)


def label(name):
    a, r = rank(name)
    return f"Addendum {a}" if a else f"Rev {r}" if r else "Original issue"


def _words(t):
    return set(re.findall(r"[A-Z0-9][A-Z0-9.'-]{2,}", t.upper()))


def likeness(a, b):
    """Share of the shorter text found in the other. None if either has too little text to say."""
    a, b = _words(a), _words(b)
    return len(a & b) / min(len(a), len(b)) if min(len(a), len(b)) >= 12 else None


def _quality(p):
    return ({"text": 2, "ocr": 1}.get(p["src"], 0), p["w"] or 0, -p["id"])


def resolve(pages):
    """pages: dicts with id, sheet, title, src, w, text, rank, file, picked. Returns ({id: (standing, replaced_by)}, [(key, question, why, page id)])."""
    out, asks, groups = {p["id"]: ("current", None) for p in pages}, [], {}
    for p in pages:
        k = sheet_key(p["sheet"] or "")
        if not k:  # no sheet number: only an identical text can be called a copy
            k = "text:" + re.sub(r"\s+", " ", p["text"]).strip() if len(p["text"].split()) >= 20 else f"page:{p['id']}"
        groups.setdefault(k, []).append(p)
    for k, g in groups.items():
        if len(g) < 2:
            continue
        picked = [p for p in g if p["picked"]]
        best = picked[0] if picked else max(g, key=lambda p: (p["rank"], *_quality(p)))
        for p in g:
            if p is best:
                continue
            like = likeness(p["text"], best["text"])
            alike = like is not None and like >= .55 or fuzz.token_sort_ratio(p["title"].upper(), best["title"].upper()) >= 85 and len(p["title"]) > 5
            if not alike and not picked:
                asks.append((f"number:{k}:{p['id']}", f"Two sheets are both numbered {best['sheet'] or 'the same'} but do not look alike. Are both needed?",
                             f"One is in {best['file']} and the other in {p['file']}. Both are kept until you say which to use", p["id"]))
                continue
            older = p["rank"] < best["rank"]
            out[p["id"]] = ("superseded" if older or p["rank"] > best["rank"] else "duplicate", best["id"])
            if not older and not picked and p["src"] == best["src"] == "text" and like is not None and like < .97:
                asks.append((f"differs:{k}:{p['id']}", f"Two copies of sheet {best['sheet']} have the same revision but different text. Which one is right?",
                             f"Esti is using the one in {best['file']}. The other is in {p['file']}", p["id"]))
    return out, asks


def refresh(pid):
    """Decide again for a whole project. Fast: it uses only text that has already been read."""
    files = {f["id"]: f for f in rows("select id,name from files where project_id=?", pid)}
    ps = rows("select id,file_id,idx,drawing,sheet,title,src,w,text,picked from pages where project_id=? order by id", pid)
    for p in ps:
        p["file"], p["rank"] = files[p["file_id"]]["name"].split("/")[-1], rank(files[p["file_id"]]["name"])
    draw = [p for p in ps if p["drawing"]]
    state, asks = resolve(draw)

    # Specifications: identical pages are copies, and a file that repeats most of an older one replaces it.
    text = {}
    for p in ps:
        if not p["drawing"] and len(p["text"].split()) >= 20:
            text.setdefault(p["file_id"], {}).setdefault(re.sub(r"\s+", " ", p["text"]).strip(), p)
    replaced = {}
    for new in text:
        for old in text:
            a, b = rank(files[old]["name"]), rank(files[new]["name"])
            if old != new and a < b and len(text[old]) >= 3 and len(text[old].keys() & text[new].keys()) >= .5 * len(text[old]):
                if old not in replaced or b > rank(files[replaced[old]]["name"]):
                    replaced[old] = new
    seen = {}
    for p in sorted((p for p in ps if not p["drawing"]), key=lambda p: (tuple(-x for x in p["rank"]), p["id"])):
        t = re.sub(r"\s+", " ", p["text"]).strip()
        if p["file_id"] in replaced:
            state[p["id"]] = ("superseded", seen.get(t))
        elif len(t.split()) >= 20 and t in seen:
            state[p["id"]] = ("duplicate", seen[t])
        else:
            state[p["id"]] = ("current", None)
            seen[t] = p["id"]
    for old, new in replaced.items():
        for p in draw:
            if p["file_id"] == old and state[p["id"]][0] == "current" and p["sheet"] and not p["picked"]:
                asks.append((f"missing:{sheet_key(p['sheet'])}", f"Sheet {p['sheet']} is in the original issue but not in the reissued set. Is it still part of the work?",
                             f"{files[new]['name'].split('/')[-1]} replaces {p['file']}. The sheet is kept until you say otherwise", p["id"]))

    c = db()
    c.execute("begin")
    try:
        for i, (s, by) in state.items():
            c.execute("update pages set standing=?, replaced_by=? where id=? and (standing!=? or replaced_by is not ?)", (s, by, i, s, by))
        c.execute("delete from queries where project_id=? and kind='revision' and done=0", (pid,))
        settled = {q["key"] for q in rows("select key from queries where project_id=? and kind='revision'", pid)}
        for key, question, why, page in asks:
            if key not in settled:
                insert("queries", project_id=pid, page_id=page, question=question, why=why, kind="revision", key=key)
        c.execute("commit")
    except BaseException:
        c.execute("rollback")
        raise


def pick(page_id):
    """A person says which copy to use."""
    p = one("select id,project_id,sheet from pages where id=?", page_id)
    k = sheet_key(p["sheet"])
    for o in rows("select id,sheet from pages where project_id=? and drawing=1 and sheet!=''", p["project_id"]):
        if sheet_key(o["sheet"]) == k:
            update("pages", o["id"], picked=int(o["id"] == page_id))
    refresh(p["project_id"])
