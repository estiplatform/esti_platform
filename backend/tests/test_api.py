"""The whole journey on a throwaway database: upload, read, take off with a scripted AI, price, export."""
import io
import json
import time
import zipfile

import openpyxl
import pymupdf
import pytest


@pytest.fixture(scope="module")
def c(tmp_path_factory):
    import importlib, os, sys
    os.environ["ESTI_DATA"] = str(tmp_path_factory.mktemp("data"))
    for m in [m for m in sys.modules if m.startswith("app")]:
        del sys.modules[m]
    main = importlib.import_module("app.main")
    from fastapi.testclient import TestClient
    yield TestClient(main.app)
    os.environ.pop("ESTI_DATA")


def drawing(w=2384, h=1684, no="A1"):
    d = pymupdf.open()
    p = d.new_page(width=w, height=h)
    for i, t in enumerate(["GYPSUM BOARD PARTITION TYPE P1", "PARTITION LENGTH 7450 mm", "PARTITION HEIGHT 2700 mm", "NEW DOOR SEE PLAN", "1 : 50",
                           "general notes for this sheet that make it long enough to count as readable text on the page by the app today ok"]):
        p.insert_text((100, 100 + i * 60), t, fontsize=12)
    for x in (300, 500, 700):
        p.insert_text((x, 600), "D1", fontsize=12)
    p.insert_text((w * .94, h * .96), no, fontsize=20)
    p.insert_text((w * .86, h * .88), "FLOOR PLAN", fontsize=14)
    return d.tobytes()


def wait(c, pid):
    for _ in range(200):
        j = c.get(f"/api/projects/{pid}").json()["job"]
        if not j["running"]:
            return j
        time.sleep(.05)
    raise AssertionError("still running")


def test_journey(c, monkeypatch):
    from app import ai
    pid = c.post("/api/projects", json={"name": "=Test & Co"}).json()["id"]
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("../../evil/plan drawing.pdf", drawing())
        f.writestr("cad.dwg", b"x")
    assert c.post(f"/api/projects/{pid}/files", files=[("files", ("t.zip", z.getvalue()))]).status_code == 200
    c.post(f"/api/projects/{pid}/read")
    assert not wait(c, pid)["error"]
    p = c.get(f"/api/projects/{pid}").json()
    s = p["sheets"][0]
    assert (s["sheet"], s["title"], s["scales"]) == ("A1", "FLOOR PLAN", [50])
    assert any(f["kind"] == "unread" and "PDF" in f["note"] for f in p["files"])

    I = lambda n, v, u, f: dict(name=n, kind="printed", value=v, unit=u, tag="", **{"from": f})
    from app import pipeline
    from app.store import one
    notes = pipeline.Lookup(one("select * from pages where id=?", s["id"])).sheet("")[2]
    N = lambda t: next(k for k, n in notes.items() if t in n["text"])
    base = dict(action="new", note="", formula="", inputs=[])
    reply = {"items": [
        {**base, **dict(description="=Gypsum board partition P1", division="09", unit="SM", evidence=[N("TYPE P1")], formula="l*h",
             inputs=[I("l", 7450, "mm", N("7450")), I("h", 2700, "mm", N("2700"))])},
        {**base, **dict(description="New door D1", division="08", unit="EA", evidence=[N("NEW DOOR")], formula="n",
             inputs=[{"name": "n", "kind": "count", "value": 99, "unit": "ea", "tag": "D1", "from": ""}])},
        {**base, **dict(description="Gypsum board partition trim", division="09", unit="M", evidence=[N("TYPE P1")], formula="l", inputs=[I("l", 9999, "mm", N("7450"))])},
        {**base, **dict(description="Marble floor", division="09", unit="SM", evidence=["n77"])}],
        "queries": [{"question": "Which phase?", "why": "Not shown"}]}
    monkeypatch.setattr(ai, "candidates", lambda cfg: [("x", "y")])
    monkeypatch.setattr(ai, "ask", lambda *a: (json.loads(json.dumps(reply)), "x/y"))
    c.post(f"/api/projects/{pid}/takeoff", json={"pages": [s["id"]]})
    assert not wait(c, pid)["error"]
    it = {i["description"]: i for i in c.get(f"/api/projects/{pid}/items").json()}
    assert it["=Gypsum board partition P1"]["qty"] == 20.115 and it["=Gypsum board partition P1"]["status"] == "confirmed"
    assert it["New door D1"]["qty"] == 3 and it["New door D1"]["status"] == "estimate"  # counted by code, not the 99 the AI said
    assert it["Gypsum board partition trim"]["qty"] is None
    assert "Marble" not in it and c.get(f"/api/projects/{pid}").json()["sheets"][0]["rejected"]

    qs = c.get(f"/api/projects/{pid}/queries").json()
    assert len(qs) == 2
    c.post(f"/api/queries/{next(q['id'] for q in qs if q['item_id'])}", json={"qty": 12.5, "answer": "Site visit"})
    # A checked line survives reading the sheet again, and is not duplicated.
    c.post(f"/api/projects/{pid}/takeoff", json={"pages": [s["id"]]}); wait(c, pid)
    items = c.get(f"/api/projects/{pid}/items").json()
    assert [i["qty"] for i in items if i["description"] == "Gypsum board partition trim"] == [12.5]

    r = c.post(f"/api/pages/{s['id']}/measure", json=dict(kind="area", points=[[0, 0], [1440, 0], [1440, 720], [0, 720]], scale=50, description="Floor tile", division="09"))
    assert abs(r.json()["qty"] - (25.4 * 12.7)) < .01
    for i in c.get(f"/api/projects/{pid}/items").json():
        c.patch(f"/api/items/{i['id']}", json={"labour": 10, "material": 20})
    c.put(f"/api/projects/{pid}/subs", json={"division": "08", "name": "Doors Inc", "amount": 5000})
    t = c.get(f"/api/projects/{pid}").json()["totals"]
    want = (20.115 + 12.5 + 322.58) * 1.1 * 30 + 5000
    assert abs(t["subtotal"] - want) < .5 and abs(t["total"] - want * 1.25) < 1
    wb = openpyxl.load_workbook(io.BytesIO(c.get(f"/api/projects/{pid}/estimate.xlsx").content))
    cells = [x for row in wb["Estimate"].iter_rows() for x in row]
    assert next(x for x in cells if x.value == "=Gypsum board partition P1").data_type == "s"
    assert c.get(f"/api/projects/{pid}/quote.docx").content[:2] == b"PK"


def test_shrunk_sheet_needs_calibration(c):
    pid = c.post("/api/projects", json={"name": "Small"}).json()["id"]
    c.post(f"/api/projects/{pid}/files", files=[("files", ("d.pdf", drawing(1224, 792)))])
    c.post(f"/api/projects/{pid}/read"); wait(c, pid)
    s = c.get(f"/api/projects/{pid}").json()["sheets"][0]
    b = dict(kind="length", points=[[0, 0], [72, 0]], scale=50, description="Wall")
    assert c.post(f"/api/pages/{s['id']}/measure", json=b).status_code == 400
    assert c.post(f"/api/pages/{s['id']}/measure", json={**b, "calibrated": True}).json()["qty"] == 1.27


def test_doors_are_locked(c):
    assert c.post("/api/projects", json={"name": "x"}, headers={"sec-fetch-site": "cross-site"}).status_code == 403
    assert c.get("/api/projects", headers={"host": "evil.com"}).status_code == 400
    c.put("/api/settings", json={"openrouter_key": "SECRETKEY1234"})
    assert "SECRET" not in c.get("/api/settings").text
    c.put("/api/settings", json=c.get("/api/settings").json())
    from app.store import settings
    assert settings()["openrouter_key"] == "SECRETKEY1234"


def test_env_key_is_used_until_one_is_saved(c, monkeypatch):
    from app import store
    monkeypatch.setenv("OPENROUTER_API_KEY", "from-env-1111")
    c.put("/api/settings", json={"openrouter_key": ""})
    assert store.settings()["openrouter_key"] == "from-env-1111"
    assert c.get("/api/settings").json()["openrouter_key"] == "•••• 1111"
    c.put("/api/settings", json={"openrouter_key": "saved-2222"})
    assert store.settings()["openrouter_key"] == "saved-2222"
    c.put("/api/settings", json={"openrouter_key": ""})


def test_a_revised_set_replaces_the_old_one(c):
    pid = c.post("/api/projects", json={"name": "Revised"}).json()["id"]
    for name in ("set.pdf", "set Rev1.pdf", "copy of set Rev1.pdf"):
        c.post(f"/api/projects/{pid}/files", files=[("files", (name, drawing()))])
    c.post(f"/api/projects/{pid}/read")
    assert not wait(c, pid)["error"]
    p = c.get(f"/api/projects/{pid}").json()
    by = {f["id"]: f["name"] for f in p["files"]}
    st = {by[s["file_id"]]: s["standing"] for s in p["sheets"]}
    assert st == {"set.pdf": "superseded", "set Rev1.pdf": "current", "copy of set Rev1.pdf": "duplicate"}
    old = next(s["id"] for s in p["sheets"] if by[s["file_id"]] == "set.pdf")
    # Work measured on a replaced sheet stays visible but is left out of the total.
    i = c.post(f"/api/pages/{old}/measure", json=dict(kind="count", points=[[1, 1], [2, 2]], description="Doors")).json()["id"]
    c.patch(f"/api/items/{i}", json={"labour": 10, "material": 0})
    assert c.get(f"/api/projects/{pid}").json()["totals"]["total"] == 0 and c.get(f"/api/projects/{pid}/items").json()[0]["replaced"] == 1
    assert c.post(f"/api/projects/{pid}/takeoff", json={"pages": [old]}).status_code == 400
    assert c.post(f"/api/pages/{old}/use").status_code == 200
    assert c.get(f"/api/projects/{pid}").json()["totals"]["subtotal"] == 20


def test_set_aside_and_bring_back(c):
    from app import store, tidy
    pid = store.insert("projects", name="tidy")
    fid = store.insert("files", project_id=pid, path="", name="x.pdf")
    pg = store.insert("pages", project_id=pid, file_id=fid, idx=0, drawing=1, sheet="S1", title="SECTIONS")
    add = lambda d, **k: store.insert("items", **{**dict(project_id=pid, page_id=pg, division="05", description=d, unit="EA", status="scope", source="ai",
                                      evidence=[{"quote": d, "for": "item"}]), **k})
    heading, checked, bolts = add("UPGRADE - LOG WALL"), add("UPGRADE - ROOF", reviewed=1), add("ANCHOR @ 1200mm O.C.")
    store.insert("queries", project_id=pid, item_id=heading, page_id=pg, question="How many?")
    tidy.refresh(pid)
    got = {i["id"]: i for i in c.get(f"/api/projects/{pid}/items").json()}
    assert got[heading]["replaced"] and got[heading]["aside"] and not got[checked]["replaced"]
    assert c.get(f"/api/projects/{pid}/queries").json() == []
    c.post(f"/api/items/{heading}/keep")
    tidy.refresh(pid)
    assert not {i["id"]: i for i in c.get(f"/api/projects/{pid}/items").json()}[heading]["replaced"]
    assert c.post(f"/api/items/{bolts}/along", json={"length": 7.5}).json()["qty"] == 8
    assert c.post(f"/api/items/{checked}/along", json={"length": 7.5}).status_code == 400


def test_adding_up_printed_lengths(c, tmp_path):
    from app import store, tidy
    d = pymupdf.open()
    p = d.new_page(width=2384, height=1684)
    for k, t in enumerate(["86.069", "16.248", "5,639", "12"]):
        p.insert_text((200 + 300 * k, 400), t, fontsize=12)
    d.save(tmp_path / "s.pdf")
    pid = store.insert("projects", name="lengths")
    fid = store.insert("files", project_id=pid, path=str(tmp_path / "s.pdf"), name="s.pdf")
    pg = store.insert("pages", project_id=pid, file_id=fid, idx=0, drawing=1, sheet="S10", title="PLAN", w=2384, h=1684)
    line = store.insert("items", project_id=pid, page_id=pg, division="22", description="Proposed 200 mm sanitary lines", unit="M", status="scope", source="ai", evidence=[{"quote": "PROPOSED 200 mm LINES", "for": "item"}])
    store.insert("items", project_id=pid, division="33", description="Pipe Installation - 200 mm PVC", unit="M", qty=110, status="confirmed", source="table")
    tidy.refresh(pid)
    seen = c.get(f"/api/pages/{pg}/lengths").json()
    assert [x["metres"] for x in seen] == [86.069, 16.248, 5.639]
    got = c.post(f"/api/items/{line}/lengths", json={"page": pg, "picks": [0, 1]}).json()
    assert got["qty"] == 102.317 and got["conflict"]
    assert any("110 m or 102.317 m" in q["question"] for q in c.get(f"/api/projects/{pid}/queries").json())
    tidy.refresh(pid)  # it stays a comparison: the pipe is counted once, from the price table
    assert [i["qty"] for i in store.rows("select qty from live_items where project_id=?", pid)] == [110]
    assert c.post(f"/api/items/{line}/lengths", json={"page": pg, "picks": [9]}).status_code == 400
