import hashlib
import math
import re
import shutil
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import ai, drive, estimate, extract, pipeline, rates, revisions, tidy
from .measure import BOQ_UNITS, quantity
from .store import DATA, ROOT, db, init, insert, one, rows, settings, update
from .verify import DIVISIONS

init()
if (one("select value from settings where key='settled'") or {}).get("value") != "2":
    # Projects read before sheets were compared: sort them out once.
    for _p in rows("select id from projects"):
        pipeline.settle(_p["id"])
    db().execute("insert into settings values('settled','2') on conflict(key) do update set value='2'")
app = FastAPI(title="Esti")
# The app has no login because it only answers this computer.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])


@app.middleware("http")
async def same_site(req: Request, call_next):
    if req.method not in ("GET", "HEAD") and req.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
        return JSONResponse({"detail": "Requests from other websites are not accepted"}, 403)
    return await call_next(req)


@app.exception_handler(pipeline.Busy)
async def busy(_, e):
    return JSONResponse({"detail": str(e)}, 409)


@app.exception_handler(ValueError)
async def bad(_, e):
    return JSONResponse({"detail": str(e)}, 400)


def need(table, id):
    r = one(f"select * from {table} where id=?", id)
    if not r:
        raise HTTPException(404, "Not found")
    return r


# ---- projects ----
class Project(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class ProjectPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=200)
    brief: str | None = Field(None, max_length=5000)
    insurance: float | None = Field(None, ge=0, le=1)
    markup: float | None = Field(None, ge=0, le=2)
    escalation: float | None = Field(None, ge=-.5, le=5)


@app.get("/api/projects")
def projects():
    out = rows("""select p.*, (select count(*) from files where project_id=p.id) files,
      (select count(*) from pages where project_id=p.id and drawing=1 and standing='current') sheets,
      (select count(*) from pages where project_id=p.id and state='done' and standing='current') sheets_read,
      (select count(*) from live_items where project_id=p.id) lines from projects p order by id desc""")
    for p in out:
        t = estimate.totals(p["id"]) if p["lines"] else None
        p["total"], p["complete"] = (t["total"], not t["open"] and not t["unpriced"]) if t else (0, False)
        p["job"] = pipeline.jobs.get(p["id"])
    return out


@app.post("/api/projects")
def new_project(b: Project):
    return {"id": insert("projects", name=b.name.strip())}


@app.get("/api/projects/{pid}")
def project(pid: int):
    p = need("projects", pid)
    p["files"] = rows("select id,name,kind,pages,note from files where project_id=? order by name", pid)
    p["sheets"] = rows("select id,file_id,idx,sheet,title,discipline,scales,src,w,h,state,read_by,error,rejected,standing,replaced_by from pages where project_id=? and drawing=1 order by file_id,idx", pid)
    names = {f["id"]: f["name"] for f in p["files"]}
    for s in p["sheets"]:
        s["revision"] = revisions.label(names[s["file_id"]])
    p["facts"] = rows("select f.*, p.idx, p.drawing, x.name file from facts f join pages p on p.id=f.page_id join files x on x.id=p.file_id where f.project_id=? order by f.id", pid)
    p["job"] = pipeline.jobs.get(pid)
    p["sections"] = sections(pid)
    p["totals"] = estimate.totals(pid)
    p["open_queries"] = one("select count(*) n from live_queries where project_id=? and done=0", pid)["n"]
    return p


_sections = {}


def sections(pid):
    """Specification sections in the package, from their printed headings."""
    n = one("select count(*) n, max(id) m from pages where project_id=? and drawing=0 and standing='current'", pid)
    key = (pid, n["n"], n["m"])
    if key not in _sections:
        seen = {}
        for p in rows("select id, text from pages where project_id=? and drawing=0 and standing='current' and text like '%ection%'", pid):
            for m in extract.SECTION.finditer(p["text"][:400] + "\n" + p["text"][-400:]):
                seen.setdefault(f"{m[1]} {m[2]} {m[3]}", p["id"])
        _sections[key] = [{"code": k, "page_id": v} for k, v in sorted(seen.items()) if k[:2] in DIVISIONS]
    return _sections[key]


@app.patch("/api/projects/{pid}")
def patch_project(pid: int, b: ProjectPatch):
    need("projects", pid)
    update("projects", pid, **b.model_dump(exclude_none=True))
    return {"ok": True}


@app.delete("/api/projects/{pid}")
def delete_project(pid: int):
    need("projects", pid)
    if pipeline.jobs.get(pid, {}).get("running"):
        raise HTTPException(409, "Stop the running work first")
    extract.close_docs()
    db().execute("delete from projects where id=?", (pid,))
    own = DATA / "projects" / str(pid)  # only files this app stored itself, never linked originals
    if own.exists():
        shutil.rmtree(own, ignore_errors=True)
    return {"ok": True}


@app.post("/api/projects/{pid}/files")
def upload(pid: int, files: list[UploadFile] = File(...)):
    need("projects", pid)
    base = pipeline.folder(pid)
    for f in files:
        rel = pipeline.safe_rel(f.filename or "file")
        out = base / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        if out.exists():
            continue
        with open(out, "wb") as d:
            shutil.copyfileobj(f.file, d)
        try:
            pipeline.add_file(pid, out, rel)
        except Exception as e:
            insert("files", project_id=pid, path=str(out), name=rel, kind="unread", note=f"Could not be opened: {str(e)[:100]}")
    return {"ok": True}


@app.post("/api/projects/{pid}/read")
def start_reading(pid: int):
    need("projects", pid)
    return pipeline.read_files(pid)


@app.post("/api/projects/{pid}/stop")
def stop(pid: int):
    if pid in pipeline.jobs:
        pipeline.jobs[pid]["stop"] = True
    return {"ok": True}


class Link(BaseModel):
    url: str


@app.post("/api/drive/list")
def drive_list(b: Link):
    fid = drive.folder_id(b.url)
    return {"id": fid, "entries": drive.listing(fid)}


class DriveImport(BaseModel):
    folder_id: str = Field(pattern=r"^[\w-]{20,}$")


@app.post("/api/projects/{pid}/drive")
def drive_import(pid: int, b: DriveImport):
    need("projects", pid)

    def run(j):
        found = list(drive.walk(b.folder_id))
        j["total"] = len(found)
        for fid, name in found:
            if j["stop"]:
                return
            rel = pipeline.safe_rel(name)
            j["message"] = rel
            out = pipeline.folder(pid) / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            try:
                if not out.exists():
                    drive.download(fid, out)
                pipeline.add_file(pid, out, rel)
            except Exception as e:
                insert("files", project_id=pid, path="", name=rel, kind="unread", note=f"Could not be downloaded: {str(e)[:100]}")
            j["done"] += 1
        pipeline.read_all(pid, j)
    return pipeline.job(pid, "download", 0, run)


# ---- pages ----
@app.get("/api/pages/{id}")
def page(id: int):
    p = need("pages", id)
    f = need("files", p["file_id"])
    p["file"], p["words_n"] = f["name"], len(p["text"].split())
    p.pop("text")
    return p


@app.get("/api/pages/{id}/image")
def image(id: int, size: int = 1600):
    p = need("pages", id)
    f = need("files", p["file_id"])
    size = 420 if size <= 420 else 1800 if size <= 1800 else 4200
    st = Path(f["path"]).stat()
    tag = hashlib.sha1(f"{f['path']}|{st.st_mtime_ns}|{p['idx']}|{size}".encode()).hexdigest()
    out = DATA / "cache" / f"{tag}.png"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(f".{id}.tmp")
        tmp.write_bytes(extract.render(f["path"], p["idx"], size))
        try:
            tmp.replace(out)
        except OSError:
            pass
    return FileResponse(out, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


@app.get("/api/pages/{id}/find")
def find(id: int, q: str, tag: bool = False):
    p = need("pages", id)
    ws = pipeline.page_words(p)
    if tag:
        on, listed = extract.find_tags(ws, q)
        return {"boxes": on, "listed": listed}
    return {"boxes": extract.find_quote(ws, q) or [], "listed": []}


@app.post("/api/pages/{id}/use")
def use_page(id: int):
    """A person chooses this copy of the sheet over the others."""
    p = need("pages", id)
    if pipeline.jobs.get(p["project_id"], {}).get("running"):
        raise HTTPException(409, "Wait for the running work to finish first")
    if not p["drawing"] or not p["sheet"]:
        raise HTTPException(400, "This page has no sheet number to compare")
    revisions.pick(id)
    pipeline.settle(p["project_id"])
    return {"ok": True}


# ---- AI ----
class TakeOff(BaseModel):
    pages: list[int] = Field(min_length=1, max_length=500)


@app.post("/api/projects/{pid}/takeoff")
def takeoff(pid: int, b: TakeOff):
    need("projects", pid)
    if not ai.candidates(settings()):
        raise HTTPException(400, "No AI model is set up. Check Settings.")
    return pipeline.take_off(pid, b.pages)


@app.post("/api/projects/{pid}/brief")
def brief(pid: int):
    need("projects", pid)
    return pipeline.make_brief(pid)


# ---- BOQ lines ----
class Item(BaseModel):
    division: str | None = None
    description: str | None = Field(None, min_length=2, max_length=300)
    unit: str | None = None
    qty: float | None = Field(None, ge=0)
    waste: float | None = Field(None, ge=0, le=2)
    labour: float | None = Field(None, ge=0)
    material: float | None = Field(None, ge=0)
    rate_src: str | None = Field(None, max_length=300)
    note: str | None = Field(None, max_length=400)
    reviewed: bool | None = None


def _check(v):
    if v.get("unit") is not None and v["unit"] not in BOQ_UNITS:
        raise HTTPException(400, "Unknown unit")
    if v.get("division") is not None and v["division"] not in DIVISIONS:
        raise HTTPException(400, "Unknown division")


@app.get("/api/projects/{pid}/items")
def items(pid: int):
    out = rows("select i.*, not exists(select 1 from live_items l where l.id=i.id) replaced from items i where project_id=? order by division,id", pid)
    for i in out:
        i["spacing"] = tidy.spacing(i)
    return out


@app.post("/api/projects/{pid}/items")
def add_item(pid: int, b: Item):
    need("projects", pid)
    v = b.model_dump(exclude_none=True)
    _check(v)
    if not v.get("description"):
        raise HTTPException(400, "Describe the item first")
    unit = v.setdefault("unit", "EA")
    v.setdefault("division", "01")
    v.setdefault("waste", pipeline.default_waste(unit))
    v["reviewed"] = 1
    st = "confirmed" if v.get("qty") is not None else "scope"
    return {"id": insert("items", project_id=pid, status=st, source="manual", reasons=["Entered by you"], **v)}


@app.patch("/api/items/{id}")
def patch_item(id: int, b: Item):
    i = need("items", id)
    v = b.model_dump(exclude_unset=True)
    _check(v)
    for k in ("description", "unit", "division", "waste", "reviewed"):
        if k in v and v[k] is None:
            v.pop(k)
    if "qty" in v and v["qty"] != i["qty"]:
        was = "" if i["qty"] is None else f" (was {i['qty']:g})"
        v["status"], v["reasons"] = ("confirmed", [f"Quantity entered by you{was}"]) if v["qty"] is not None else ("scope", ["No quantity yet"])
        v["reviewed"] = v["qty"] is not None
        if v["qty"] is not None:
            db().execute("update queries set done=1, answer=? where item_id=? and done=0", (f"{v['qty']:g} {v.get('unit', i['unit'])}", id))
    if v.get("unit") and v["unit"] != i["unit"] and "qty" not in v:
        # A rate or a proven quantity in the old unit means nothing in the new one.
        v.update(qty=None, labour=None, material=None, rate_src="", status="scope", reviewed=False,
                 reasons=[f"The unit changed from {i['unit']} to {v['unit']}, so the quantity and rate were cleared"])
    if "reviewed" in v:
        v["reviewed"] = int(v["reviewed"])
    update("items", id, **v)
    return one("select * from items where id=?", id)


class Along(BaseModel):
    length: float = Field(gt=0, le=100000)


@app.post("/api/items/{id}/along")
def along(id: int, b: Along):
    """The drawing prints a spacing. A person gives the length, and the count follows."""
    i = need("items", id)
    if not tidy.spacing(i):
        raise HTTPException(400, "This line has no single spacing printed for it")
    v = tidy.along(i, b.length)
    update("items", id, **v)
    db().execute("update queries set done=1, answer=? where item_id=? and done=0", (f"{v['qty']:g} EA, over {b.length:g} m", id))
    return one("select * from items where id=?", id)


@app.get("/api/pages/{id}/lengths")
def lengths(id: int):
    p = need("pages", id)
    if p["src"] == "ocr" and not pipeline.fine_path(p).exists():
        p = pipeline.read_finely(p)  # the quick first reading of a scan misses small dimensions
    return extract.printed_lengths(pipeline.page_words(p))


class Lengths(BaseModel):
    page: int
    picks: list[int] = Field(min_length=1, max_length=60)


@app.post("/api/items/{id}/lengths")
def add_lengths(id: int, b: Lengths):
    """A person points at the printed dimensions that belong to this line. The server reads them again and adds them up."""
    i, p = need("items", id), need("pages", b.page)
    if i["unit"] != "M" or p["project_id"] != i["project_id"]:
        raise HTTPException(400, "Only lines measured in metres can be added up this way")
    if i["source"] == "table":
        raise HTTPException(400, "This quantity comes from the client's price table")
    all_, picks = extract.printed_lengths(pipeline.page_words(p)), sorted(set(b.picks))
    if picks[0] < 0 or picks[-1] >= len(all_):
        raise HTTPException(400, "Those dimensions have changed. Open the drawing again")
    got = [all_[k] for k in picks]
    names = [f"length_{k}" for k in range(1, len(got) + 1)]
    qty = quantity(" + ".join(names), {n: (g["metres"], "m") for n, g in zip(names, got)}, "M")["value"]
    ev = [e for e in i["evidence"] if e["for"] == "item"] + [{"page_id": p["id"], "sheet": p["sheet"], "quote": g["text"], "boxes": [g["box"]], "for": "length"} for g in got]
    update("items", id, qty=qty, formula=" + ".join(names), status="estimate", reviewed=1, evidence=ev,
           inputs=[{"name": n, "kind": "printed", "value": g["metres"], "unit": "m", "sheet": p["sheet"]} for n, g in zip(names, got)],
           reasons=[f"You chose {len(got)} printed {'dimension' if len(got) == 1 else 'dimensions'} on {p['sheet'] or 'the sheet'}"] + (["Read from a scan"] if p["src"] == "ocr" else []))
    db().execute("update queries set done=1, answer=? where item_id=? and done=0 and kind=''", (f"{qty:g} M", id))
    db().execute("delete from queries where item_id=? and kind='conflict' and done=0", (id,))
    twin = next((t for t in rows("select * from live_items where project_id=? and source='table' and qty is not null", i["project_id"]) if tidy.same(i, t)), None)
    if twin and abs(twin["qty"] - qty) > .01 * qty:
        insert("queries", project_id=i["project_id"], page_id=p["id"], kind="conflict",
               question=f"Which length is right for “{twin['description']}”: {twin['qty']:g} m or {qty:g} m?",
               why=f"The client's price table says {twin['qty']:g} m. The dimensions you chose on {p['sheet']} add up to {qty:g} m, a difference of {abs(twin['qty'] - qty):.3f} m")
    return {**one("select * from items where id=?", id), "conflict": bool(twin and abs(twin["qty"] - qty) > .01 * qty)}


@app.post("/api/items/{id}/keep")
def keep(id: int):
    """Bring back a line that was set aside."""
    i = need("items", id)
    update("items", id, aside="keep")
    pipeline.refresh_repeats(i["project_id"])
    return {"ok": True}


@app.delete("/api/items/{id}")
def del_item(id: int):
    i = need("items", id)
    db().execute("delete from queries where item_id=?", (id,))
    db().execute("delete from items where id=?", (id,))
    pipeline.refresh_repeats(i["project_id"])
    return {"ok": True}


class Shape(BaseModel):
    kind: str = Field(pattern="^(length|area|count)$")
    points: list[tuple[float, float]] = Field(min_length=1, max_length=2000)
    scale: float | None = Field(None, gt=0, le=20000)
    calibrated: bool = False
    height: float | None = Field(None, gt=0, le=1000)
    description: str = Field(min_length=2, max_length=300)
    division: str = "01"


@app.post("/api/pages/{id}/measure")
def measure(id: int, b: Shape):
    """A person measured this on the sheet. The server works out the quantity from the points and the scale."""
    p = need("pages", id)
    _check({"division": b.division})
    if b.kind == "count":
        qty, unit, how = len(b.points), "EA", f"{len(b.points)} marked on {p['sheet'] or 'the sheet'}"
    else:
        if not b.scale:
            raise HTTPException(400, "Set the drawing scale first")
        if p["w"] < 1500 and not b.calibrated:
            raise HTTPException(400, "This sheet was shrunk, so its printed scale is wrong. Calibrate it against a printed dimension first.")
        k = b.scale * 0.0254 / 72  # a PDF point is 1/72 inch of paper
        pts = b.points
        if b.kind == "length":
            if len(pts) < 2:
                raise HTTPException(400, "Mark at least two points")
            qty, unit = sum(math.dist(a, c) for a, c in zip(pts, pts[1:])) * k, "M"
            how = f"Measured {qty:.2f} m on {p['sheet'] or 'the sheet'} at 1:{b.scale:g}"
            if b.height:
                how += f", times a height of {b.height:g} m you entered"
                qty, unit = qty * b.height, "SM"
        else:
            if len(pts) < 3:
                raise HTTPException(400, "Mark at least three points")
            qty, unit = abs(sum(a[0] * c[1] - c[0] * a[1] for a, c in zip(pts, pts[1:] + pts[:1]))) / 2 * k * k, "SM"
            how = f"Measured on {p['sheet'] or 'the sheet'} at 1:{b.scale:g}"
            if b.height:
                how += f", times a depth of {b.height:g} m you entered"
                qty, unit = qty * b.height, "CM"
    i = insert("items", project_id=p["project_id"], page_id=id, division=b.division, description=b.description, unit=unit, qty=round(qty, 3),
               status="confirmed" if b.kind == "count" else "estimate", reasons=[how], source="measured", ref=p["sheet"], reviewed=1,
               waste=pipeline.default_waste(unit), shape={"kind": b.kind, "points": b.points})
    return {"id": i, "qty": round(qty, 3), "unit": unit}


@app.post("/api/files/{id}/import")
def import_table(id: int):
    """Bring in quantities the client or you already tabulated."""
    n = pipeline.import_table(need("files", id))
    if n is None:
        raise HTTPException(409, "These quantities are already in the BOQ")
    return {"added": n}


# ---- queries ----
class Answer(BaseModel):
    answer: str = Field("", max_length=1000)
    qty: float | None = Field(None, gt=0)


@app.get("/api/projects/{pid}/queries")
def queries(pid: int):
    return rows("""select q.*, p.sheet, p.title, i.unit, i.description item from live_queries q left join pages p on p.id=q.page_id
                   left join items i on i.id=q.item_id where q.project_id=? order by q.done, q.id""", pid)


@app.post("/api/queries/{id}")
def answer(id: int, b: Answer):
    q = need("queries", id)
    text = b.answer.strip()
    if b.qty and q["item_id"]:
        i = need("items", q["item_id"])
        update("items", i["id"], qty=b.qty, status="confirmed", reviewed=1, reasons=[f"You answered: {b.qty:g} {i['unit']}" + (f". {text}" if text else "")])
        text = f"{b.qty:g} {i['unit']}" + (f". {text}" if text else "")
    update("queries", id, answer=text, done=1)
    return {"ok": True}


# ---- rates ----
@app.get("/api/rates")
def rate_list(q: str = ""):
    return {"total": one("select count(*) n from rates")["n"], "sources": rows("select source, year, count(*) n from rates group by source, year"),
            "rates": rows("select * from rates where description like ? order by description limit 300", f"%{q}%")}


def _add_rates(found):
    n = 0
    for r in found:
        if not one("select id from rates where description=? and unit=? and source=? and round(labour+material,2)=?", r["description"], r["unit"], r["source"], round(r["labour"] + r["material"], 2)):
            insert("rates", **r)
            n += 1
    return n


@app.post("/api/rates/upload")
def rate_upload(file: UploadFile = File(...)):
    tmp = DATA / "rates" / pipeline.safe_rel(file.filename or "rates.xlsx").split("/")[-1]
    if tmp.suffix.lower() not in (".xlsx", ".xlsm"):
        raise HTTPException(400, "Add an Excel estimate (.xlsx)")
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_bytes(file.file.read())
    try:
        found = rates.parse_estimate(tmp)
    except Exception:
        raise HTTPException(400, "That workbook could not be opened")
    if not found:
        raise HTTPException(400, "No priced lines found. The sheet needs Description, Unit and Unit cost columns.")
    return {"added": _add_rates(found)}


@app.post("/api/files/{id}/rates")
def rates_from_file(id: int):
    return {"added": _add_rates(rates.parse_estimate(need("files", id)["path"]))}


@app.get("/api/items/{id}/rates")
def item_rates(id: int):
    i = need("items", id)
    return rates.match(i["description"], i["unit"], rows("select * from rates"), 8)


@app.post("/api/projects/{pid}/price")
def price(pid: int):
    """Fill empty rates where a past estimate has a close match. Everything filled stays marked with its source."""
    lib, n = rows("select * from rates"), 0
    for i in rows("select * from live_items where project_id=? and labour is null and material is null", pid):
        m = rates.match(i["description"], i["unit"], lib, 8)
        r = next((x for x in sorted(m, key=lambda x: -x["words"]) if rates.safe_to_fill(i["description"], x, m)), None)
        if r:
            update("items", i["id"], labour=r["labour"], material=r["material"], rate_src=f"{r['description']} ({r['source']}, {r['year'] or 'no year'}, {r['score']}% match)"[:300])
            n += 1
    return {"priced": n}


@app.get("/api/projects/{pid}/suggestions")
def suggestions(pid: int):
    """The nearest past rate for each line that has a quantity but no rate. A person has to accept it."""
    lib, out = rows("select * from rates"), {}
    for i in rows("select id,description,unit from live_items where project_id=? and qty is not null and labour is null and material is null", pid):
        m = rates.match(i["description"], i["unit"], lib, 1)
        if m and m[0]["score"] >= 55:
            out[i["id"]] = {**m[0], "size_differs": rates.sizes(i["description"]) != rates.sizes(m[0]["description"])}
    return out


class Sub(BaseModel):
    division: str
    name: str = Field("", max_length=120)
    amount: float | None = Field(None, ge=0)


@app.get("/api/projects/{pid}/subs")
def subs(pid: int):
    return rows("select * from subs where project_id=?", pid)


@app.put("/api/projects/{pid}/subs")
def put_sub(pid: int, b: Sub):
    need("projects", pid)
    _check({"division": b.division})
    if not b.name.strip() and b.amount is None:
        db().execute("delete from subs where project_id=? and division=?", (pid, b.division))
    else:
        db().execute("insert into subs values(?,?,?,?) on conflict(project_id,division) do update set name=excluded.name, amount=excluded.amount", (pid, b.division, b.name.strip(), b.amount))
    return {"ok": True}


def _file(data, name, mime):
    name = re.sub(r"[^A-Za-z0-9 _-]", "", name).strip()[:80] or "project"
    return Response(data, media_type=mime[1], headers={"Content-Disposition": f'attachment; filename="{name}{mime[0]}"'})


@app.get("/api/projects/{pid}/estimate.xlsx")
def xlsx(pid: int):
    return _file(estimate.workbook(pid), "ESTIMATE - " + need("projects", pid)["name"], (".xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))


@app.get("/api/projects/{pid}/quote.docx")
def docx(pid: int, company: str = "", days: int = 60):
    return _file(estimate.quote_docx(pid, company[:120], days), "QUOTE - " + need("projects", pid)["name"], (".docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"))


# ---- settings ----
class Settings(BaseModel):
    openrouter_key: str | None = None
    openrouter_models: str | None = None
    ollama_url: str | None = Field(None, pattern=r"^http://(127\.0\.0\.1|localhost)(:\d+)?/?$")
    ollama_model: str | None = None
    provider_order: str | None = None


@app.get("/api/settings")
def get_settings():
    s = settings()
    s["openrouter_key"] = "•••• " + s["openrouter_key"][-4:] if s["openrouter_key"] else ""  # never sent back to the browser
    s["active"] = [f"{p}/{m}" for p, m in ai.candidates(settings())]
    s["divisions"], s["units"] = DIVISIONS, list(BOQ_UNITS)
    return s


@app.put("/api/settings")
def put_settings(b: Settings):
    for k, v in b.model_dump(exclude_none=True).items():
        if "••••" in v:
            continue
        db().execute("insert into settings values(?,?) on conflict(key) do update set value=excluded.value", (k, v.strip()))
    ai._rest.clear()
    return get_settings()


@app.post("/api/settings/test")
def test_ai():
    try:
        _, m = ai.ask(settings(), "Reply in JSON.", 'Return {"ok": true}', [], {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"], "additionalProperties": False})
        return {"ok": True, "message": f"Working. Answered by {m.split('/', 1)[1]}."}
    except ai.AIUnavailable as e:
        return {"ok": False, "message": str(e)}


DIST = ROOT / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "Not found")
        f = (DIST / path).resolve()
        return FileResponse(f if path and f.is_file() and f.is_relative_to(DIST.resolve()) else DIST / "index.html")
