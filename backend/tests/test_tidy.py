"""Setting lines aside: real work must never be hidden, and nothing is lost."""
from app import tidy


def line(desc, *quotes, unit="EA", **k):
    return {"description": desc, "unit": unit, "qty": None, "division": "05", "source": "ai", "page_id": 1, "ref": "S1",
            "evidence": [{"quote": q, "for": "item"} for q in quotes or (desc,)], **k}


def test_a_label_for_something_existing_is_not_demolition():
    i = line("Existing footing removal", "EXISTING FOOTING")
    assert "existing" in tidy.not_work(i, "SECTIONS")
    assert not tidy.not_work(i, "DEMOLITION PLAN")
    shims = line("Existing shims removal", "EXISTING SHIMS")
    assert not tidy.not_work(shims, "SECTIONS", "EXISTING SHIMS TO BE REMOVED, THEN NAIL HDPE UNDER BEAM")


def test_rules_and_headings_go_but_work_stays():
    out = lambda *a, title="SECTIONS": tidy.not_work(line(*a), title)
    assert out("Edge distance (minimum 16mm)", "16mm MIN. EDGE DISTANCE")
    assert out("Copper pipe, max 150 mm", "MAX. 150mm COPPER PIPE")
    assert out("Upgrade - log wall", "UPGRADE - LOG WALL")
    assert out("Sill gasket membrane", title="GENERAL NOTES & TYPICAL DETAILS")
    for work in ("FULLY DECAYED LOG TO BE REPLACED, SEE DETAIL", "BASE PLATE SEE TYP. DETAIL", "BEDDING MATERIAL MIN 100 mm", "NEW DOWNSPOUT & SPLASH PAD"):
        assert not out(work), work
    assert not out("Remove plywood shims", "EXISTING GAP FILLED WITH PLYWOOD SHIMS", "REMOVE PLYWOOD SHIMS AND CLEAN CONCRETE SURFACE")


def test_only_true_repeats_match():
    a = line("Saw cut slab at East downpipe locations", unit="SM")
    assert tidy.same(a, dict(a)) and not tidy.same(a, line("Saw cut slab at West downpipe locations", unit="SM"))
    assert not tidy.same(line('Anchor bolts 1/4" x 1 1/2"'), line('Anchor bolts 1/4" x 1 3/4"'))
    assert not tidy.same(line("Simpson HGA10KT ties"), line("Simpson HGA12KT ties"))
    table = line("Pipe Installation - 200 mm Schedule 40 PVC", unit="M", source="table", page_id=None, division="33")
    assert tidy.same(line('Proposed 8" (200 mm) sanitary lines', unit="M"), table)
    assert not tidy.same(line('Proposed 4" (100 mm) sanitary lines', unit="M"), table)
    assert not tidy.same(line('Connect proposed 200 mm sanitary pipe to existing', unit="M"), table)


def test_a_length_and_the_printed_spacing_give_the_count():
    i = line("New 12 mm galvanized anchor @ 1200mm O.C.")
    assert tidy.spacing(i) == (1200, "mm")
    got = tidy.along(i, 7.5)
    assert got["qty"] == 8 and got["status"] == "estimate"  # 7.5 / 1.2 = 6.25, so 7 spaces and 8 anchors
    assert tidy.spacing(line("2 rows @ 250mm O.C. staggered @ 125mm O.C.")) is None
    assert tidy.spacing(line("Studs @ 400 o/c", unit="M")) is None


def test_printed_lengths_have_one_meaning():
    from app import extract
    ws = [(10, 10 + 40 * k, 60, 20 + 40 * k, t, k) for k, t in enumerate(["5,639", "86.069", "7450", "3.2 m", "663.96", "13", "2026", "[21'-8\"]", "200mm", "2700 mm"])]
    assert [x["metres"] for x in extract.printed_lengths(ws)] == [5.639, 86.069, 7.45, 3.2, 2.7]
