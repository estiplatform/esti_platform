import glob
import pytest
from app import extract, rates
from app.measure import MeasureError, numbers_in, quantity, value_supported
from app.verify import verify

DRIVE = "D:/esti_platform/data/drive/"
WATSON = glob.glob(DRIVE + "Watson*/Appendix B*")


def test_units_multiply_out():
    assert quantity("l*h", {"l": (3000, "mm"), "h": (2.4, "m")}, "SM")["value"] == 7.2
    assert quantity("n*l*w*d", {"n": (4, "ea"), "l": (600, "mm"), "w": (600, "mm"), "d": (250, "mm")}, "CM")["value"] == .36
    assert quantity("ceil(l/s)+1", {"l": (18.15, "m"), "s": (400, "mm")}, "EA")["value"] == 47

@pytest.mark.parametrize("f,u", [("l*h", "M"), ("l+l*h", "SM"), ("l*2.7", "M"), ("l*1000", "M"), ("__import__('os')", "EA"), ("l.real", "M"), ("l**9", "M")])
def test_bad_formulas_are_refused(f, u):
    with pytest.raises(MeasureError):
        quantity(f, {"l": (3, "m"), "h": (2, "m")}, u)

def test_numbers():
    assert value_supported(600, "mm", "600 x 600 PAD")[0]
    assert not value_supported(600, "m", "600 x 600 PAD")[0]
    assert not value_supported(19, "ea", "19mm dia rod")[0]
    assert not value_supported(610, "mm", "600 x 600")[0]
    assert value_supported(12.5, "ft", "12'-6\"")[0]
    assert (1200.0, None) in numbers_in("1,200")

def W(*lines):
    return [(j * 40, i * 20, j * 40 + 30, i * 20 + 8, t, i) for i, l in enumerate(lines) for j, t in enumerate(l.split())]

class Look:
    def __init__(self, ws, src="text"):
        self.page, self.ws, self.notes = {"id": 1, "sheet": "A1", "src": src}, ws, extract.notes(ws)
    def __call__(self, ref):
        return (self.page, self.notes[ref]) if ref in self.notes else None
    def tags(self, ref, tag):
        return self.page, *extract.find_tags(self.ws, tag)

def run(raw, *lines, src="text"):
    l = Look([(j * 40, i * 60, j * 40 + 30, i * 60 + 8, t, i) for i, x in enumerate(lines) for j, t in enumerate(x.split())], src)
    return verify({**BASE, **raw}, l.page, l)

BASE = {"description": "Type X gypsum board", "action": "new", "division": "09", "unit": "SM", "evidence": ["n1"], "note": "", "inputs": [], "formula": ""}
SHEET = ("15.9 TYPE X GYPSUM BOARD", "WALL LENGTH 7450 mm", "WALL HEIGHT 2700 mm", "7450")
def inp(n, v, u, f): return {"name": n, "kind": "printed", "value": v, "unit": u, "from": f, "tag": ""}

def test_invented_items_are_rejected():
    assert run({"evidence": ["n9"]}, *SHEET)[0] is None
    assert "something else" in run({"description": "Marble cladding"}, *SHEET)[1]
    assert run({"description": "Existing slab on grade"}, "EXISTING SLAB ON GRADE")[0] is None
    assert run({"description": "Remove existing slab", "action": "remove"}, "REMOVE EXISTING SLAB")[0]

def test_invented_height_gets_no_quantity():
    item, _ = run({"inputs": [inp("l", 7450, "mm", "n2"), inp("h", 2400, "mm", "n3")], "formula": "l*h"}, *SHEET)
    assert item["status"] == "scope" and item["qty"] is None

def test_proven_and_chosen_dimensions():
    ok = {"inputs": [inp("l", 7450, "mm", "n2"), inp("h", 2700, "mm", "n3")], "formula": "l*h"}
    item, _ = run(ok, *SHEET)
    assert (item["status"], item["qty"]) == ("confirmed", 20.115)
    ok["inputs"][0]["from"] = "d1"
    assert run(ok, *SHEET)[0]["status"] == "estimate"
    assert run(ok, *SHEET, src="ocr")[0]["status"] == "estimate"

def test_materials_come_from_the_drawing():
    item, _ = run({"description": "Steel studs 38x140 at 400", "division": "05", "unit": "EA"}, "38x140 STUDS @ 400 O.C.")
    assert "steel" not in item["description"].lower() and item["division"] == "06"
    assert run({"description": "Concrete slab"}, "EXISTING SLAB ON GRADE, THICKNESS AND REINFORCEMENT UNKNOWN")[0] is None

def test_grades_come_from_the_drawing():
    item, _ = run({"description": "New 38x89 SPF sill plate", "unit": "M"}, "INSTALL NEW 38x89 PWF SILL PLATE")
    assert "PWF" in item["description"] and "SPF" not in item["description"]
    assert run({"description": "New HGA-10 tie, 38x89 PWF"}, "NEW HGA10 TIE ON 38x89 PWF")[0]["description"].startswith("New HGA-10")

def test_stated_total_beats_each_side():
    from app.verify import apply_stated
    ws = W("NEW HGA10 (1) EACH SIDE OF POST - (2) TOTAL")
    look = Look(ws)
    item, _ = verify({**BASE, "description": "New HGA10 each side of post", "unit": "EA", "inputs": [inp("n", 1, "ea", "n1")], "formula": "n"}, look.page, look)
    got = apply_stated([item], look.page, look.notes)
    assert 2 in [i["qty"] for i in got]

def test_note_numbers_do_not_leak():
    from app.pipeline import plain
    assert plain("Needed for removal (n3, n4).") == "Needed for removal." and "n5" not in plain("the log in n5?")

def test_count_in_one_note_is_not_a_total():
    item, _ = run({"description": "Titen anchors", "unit": "EA", "inputs": [inp("n", 2, "ea", "n1")], "formula": "n"}, "FRFP C/W (2) 12x63 TITEN HD ANCHORS")
    assert item["qty"] == 2 and item["status"] == "estimate" and "one note" in item["reasons"][0]

def test_cut_off_reply_keeps_complete_items():
    from app.ai import parse_json
    assert len(parse_json('{"items": [{"description": "a", "inputs": [{"x": 1}]}, {"description": "b')["items"]) == 1

def test_quote_needs_whole_words():
    assert extract.find_quote(W("SLAB 16000 LONG"), "600") is None
    assert extract.find_quote(W("SLAB 600 LONG"), "600")

@pytest.mark.skipif(not WATSON, reason="tender files not downloaded")
def test_real_sheet_counts_and_title():
    f = WATSON[0]
    ws = extract.words(f, 3)
    on, listed = extract.find_tags(ws, "F1")
    assert (len(on), len(listed)) == (24, 1)
    assert [len(x) for x in extract.find_tags(ws, "F2")] == [4, 1]
    no, title = extract.title_block(extract.spans(f, 3), *extract.page_size(f, 3))
    assert no == "S1.0" and "EXISTING FOUNDATION" in title
    assert extract.scales("\n".join(extract.lines(ws))) == [100]

@pytest.mark.skipif(not WATSON, reason="tender files not downloaded")
def test_real_rates_and_tables():
    rs = [r for f in glob.glob(DRIVE + "ESTIMATE*.xlsx") for r in rates.parse_estimate(f)]
    assert len(rs) > 300
    assert "gypsum" in rates.match("Ceiling gypsum board 15.9mm", "SM", rs)[0]["description"].lower()
    t = rates.parse_quantity_table(glob.glob(DRIVE + "Construction*/2.*.xlsx")[0])
    assert t[0]["description"] == "Saw Cut" and t[0]["qty"] == 560 and t[0]["unit"] == "M"
    w = rates.parse_quantity_table(glob.glob(DRIVE + "Watson*/*.xlsx")[0])
    assert len(w) == 71 and any(r["qty"] is None for r in w)


@pytest.mark.parametrize("t,want", [
    ("INSTALL NEW 38x89 SPF @ 400mm O.C.; ALLOW REPLACEMENT OF 10 STUDS FOR BIDDING PURPOSES", (10, "ea")),
    ("PWF SILL PLATE C/W SILL GASKET; ALLOW FOR 7.5m FOR BIDDING PURPOSES", (7.5, "m")),
    ("CONCTRATOR TO ALLOW FOR 215 LINEAR METER OF EXTERIOR LOG", (215, "m")),
    ("(2) 9.5x250mm GRK RSS EACH SIDE OF TIMBER COLUMN ; (4) TOTAL", (4, "ea")),
    ("ALLOW FOR A35 FRAMING CLIP AT 400 O.C.", None), ("CONDUITS (MAX QUANTITY: 6)", None), ("TOTAL AIR (%) 4-7", None),
    ("ALLOW 12mm GAP", None), ("PROVIDE BOX-OUTS TO ALLOW FOR ACCESS TO PIPE", None)])
def test_stated_quantities(t, want):
    from app.measure import stated_quantity
    got = stated_quantity(t)
    assert (got[:2] if got else None) == want


def test_a_rate_is_only_filled_when_words_and_sizes_agree():
    from app import rates
    R = [dict(description=d, unit="M", labour=p, material=0) for d, p in (("150 mm Dia Sanitary Pipe", 90), ("100 mm Dia Sanitary Pipe", 60), ("Concrete Curb", 10), ("Concrete curb", 20))]

    def fill(d):
        m = rates.match(d, "M", R, 8)
        return next((x["labour"] for x in sorted(m, key=lambda x: -x["words"]) if rates.safe_to_fill(d, x, m)), None)
    assert fill("New 100 mm dia sanitary pipe") == 60
    assert fill("New 200 mm dia sanitary pipe") is None  # nearest is another size
    assert fill("New concrete curb") is None  # past jobs disagree on the price


def test_footing_schedules_that_disagree_are_queried():
    from app import schedules
    def ws(size, at):
        rows = [["PAD", "FOOTING", "SCHEDULE"], ["PF1", *size.split()]]
        out = []
        for y, r in enumerate(rows):
            x = 100
            for k, t in enumerate(r):
                x += 60 if y and k == 1 else 0
                out.append((x, 100 + 14 * y, x + 8 * len(t), 110 + 14 * y, t, y))
                x += 8 * len(t) + 4
        return out + [(900 + 40 * i, 700, 920 + 40 * i, 710, "PF1", 50 + i) for i in range(at)]
    p = lambda i: {"id": i, "sheet": f"S{i}", "title": "FOUNDATION PLAN"}
    items, bad = schedules.footings([(p(1), ws("1200 X 1200 X 400 DP.", 3))])
    assert not bad and items[0]["qty"] == 1.728 and items[0]["status"] == "estimate"
    items, bad = schedules.footings([(p(1), ws("1200 X 1200 X 400 DP.", 3)), (p(2), ws("1500 X 1200 X 400 DP.", 1))])
    assert not items and bad[0][0] == "PF1"


def test_rows_and_each_side_are_not_quantities():
    from app.measure import value_supported
    assert not value_supported(4, "m", "4-ROWS OF 19x89mm STRAPPING")[0]
    assert value_supported(86.069, "m", "86.069")[0] and value_supported(7.5, "m", "ALLOW FOR 7.5m")[0]
    from app.verify import verify
    page = {"id": 1, "sheet": "S1", "src": "text"}
    notes = {"n1": "NEW HGA10 TIE, (1) EACH SIDE OF TIMBER POST", "n2": "REPLACE DECAYED BOTTOM LOG COURSE AT GARAGE"}

    class Look:
        def __call__(self, ref):
            return (page, {"text": notes[ref], "boxes": [[0, 0, 1, 1]], "kind": "note"}) if ref in notes else None
        def tags(self, ref, tag):
            return page, [], []
    raw = dict(action="new", division="06", unit="EA", evidence=["n1"], description="New HGA10 tie", formula="n", inputs=[{"name": "n", "kind": "printed", "value": 1, "unit": "ea", "from": "n1"}])
    item, _ = verify(raw, page, Look())
    assert item["qty"] is None and "in each place" in item["reasons"][0]
    # A loose paraphrase keeps the drawing's words and loses the model's numbers.
    item, _ = verify({**raw, "evidence": ["n2"], "description": "Structural timber member supply"}, page, Look())
    assert item["description"] == notes["n2"] and item["qty"] is None


def test_a_total_belongs_to_what_comes_before_it():
    from app.verify import apply_stated
    page = {"id": 1, "sheet": "S1", "src": "text"}
    n = {"text": "NEW HGA10, (1) EACH SIDE OF TIMBER POST - (2) TOTAL, C/W (4) 45mm TITEN TURBO TO CONCRETE", "boxes": [[0, 0, 1, 1]], "kind": "note"}
    screw = dict(description="New Titen Turbo into concrete", division="05", unit="EA", qty=None, status="scope", reasons=[], evidence=[{"for": "item", "boxes": n["boxes"]}])
    out = apply_stated([screw], page, {"n1": n})
    assert out[0]["qty"] is None and out[1]["qty"] == 2 and "HGA10" in out[1]["description"]
