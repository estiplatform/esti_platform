from app.revisions import rank, resolve, sheet_key

BODY = "GRADE BEAM LAYOUT FOR SERVICE SHAFT WITH NEW SLAB AND PIPE TRENCH ALONG CORRIDOR FROM GRID SIXTEEN TO SEVENTEEN PLUS NOTES"


def sheet(id, file, text=BODY, **k):
    return {"id": id, "sheet": "S10", "title": "BASEMENT FLOOR PLAN", "src": "text", "w": 2800, "text": text, "rank": rank(file), "file": file, "picked": 0, **k}


def test_revision_from_the_file_name():
    assert rank("a/Drawings - Rev1.pdf") > rank("a/Specs & Drawings.pdf")
    assert rank("Plans rev C.pdf") > rank("Plans Rev B.pdf") > rank("Plans.pdf")
    assert rank("Pleasant Camp - Addendum #01.pdf") > rank("Drawings Rev 3.pdf")
    assert rank("Revised review of revenue.pdf") == (0, 0)
    assert sheet_key("MO1") == sheet_key("M-01") == "M01"


def test_latest_wins_even_as_a_scan_and_copies_never_count_twice():
    got, asks = resolve([sheet(1, "Set.pdf"), sheet(2, "Set Rev1.pdf", src="ocr", w=792), sheet(3, "Full set Rev1.pdf", src="ocr", w=792)])
    assert got == {1: ("superseded", 2), 2: ("current", None), 3: ("duplicate", 2)} and not asks


def test_different_sheets_with_one_number_are_kept_and_queried():
    other = "ROOF DRAIN AND PARAPET FLASHING DETAILS WITH MEMBRANE UPSTAND INSULATION TAPER SCUPPER OVERFLOW COPING CLIPS SEALANT BACKER ROD"
    got, asks = resolve([sheet(1, "Arch.pdf"), sheet(2, "Shop.pdf", other, title="ROOF DETAILS")])
    assert {s for s, _ in got.values()} == {"current"} and len(asks) == 1 and "Arch.pdf" in asks[0][2] and "Shop.pdf" in asks[0][2]


def test_a_persons_choice_beats_the_revision():
    got, _ = resolve([sheet(1, "Set.pdf", picked=1), sheet(2, "Set Rev1.pdf")])
    assert got[1] == ("current", None) and got[2] == ("superseded", 1)


def test_same_revision_different_words_is_a_query():
    _, asks = resolve([sheet(1, "A.pdf"), sheet(2, "B.pdf", BODY + " ADD THREE MANHOLES AND TWO CLEANOUTS")])
    assert asks == [] or "different text" in asks[0][1]
    _, asks = resolve([sheet(1, "A.pdf", BODY + " ADD THREE MANHOLES"), sheet(2, "B.pdf", BODY + " DELETE BOTH CLEANOUTS")])
    assert len(asks) == 1 and "different text" in asks[0][1]
