"""Checks on the real tender files. The expected values live here only, never in the app."""
import re
from pathlib import Path

import pytest

from app import extract, rates, schedules

DRIVE = Path(__file__).resolve().parents[2] / "data" / "drive"


def find(pattern):
    got = sorted(DRIVE.rglob(pattern)) if DRIVE.exists() else []
    if not got:
        pytest.skip("The tender files are not on this computer")
    return str(got[0])


def test_pleasant_camp_pad_footings():
    path = find("*Pleasant Camp STRUCTURAL*.pdf")
    sheets = []
    for idx in range(len(extract.open_doc(path))):
        w, h = extract.page_size(path, idx)
        no, title = extract.title_block(extract.spans(path, idx), w, h)
        sheets.append(({"id": idx, "sheet": no, "title": title}, extract.words(path, idx)))
    items, conflicts = schedules.footings(sheets)
    count = {i["mark"]: sum(x["value"] for x in i["inputs"] if x["kind"] == "count") for i in items}
    assert count == {"PF1": 3, "PF2": 5, "PF3": 4, "PF4": 8} and sum(count.values()) == 20 and not conflicts
    assert round(sum(i["qty"] for i in items), 2) == 33.77


def test_sewer_price_table():
    got = {r["description"]: (r["qty"], r["unit"]) for r in rates.parse_quantity_table(find("*Combined Price Table.xlsx"))}
    assert got["Pipe Installation - 200 mm Schedule 40 PVC"] == (110, "M") and got["Pipe Installation - 100 mm Schedule 40 PVC"] == (95, "M")


def test_latest_sewer_s10_scan_shows_every_pipe_length(tmp_path):
    ws = extract.ocr(find("*Drawings - Rev1.pdf"), 11, tmp_path / "s10.json", fine=True)
    seen = {w[4].replace(",", ".") for w in ws}
    assert {"86.069", "16.248", "12.561", "13.317", "31.332", "19.180", "7.772"} <= seen
    assert not [w for w in ws if re.fullmatch(r"\d+\.\d{3}", w[4]) and w[2] <= w[0]]
    # Picking the lengths of each pipe adds up exactly.
    found = [g["metres"] for g in extract.printed_lengths([tuple(w) for w in ws])]
    big, small = [86.069, 16.248], [12.561, 13.317, 31.332, 19.180, 7.772]
    assert all(found.count(x) == 1 for x in big + small)
    assert round(sum(big), 3) == 102.317 and round(sum(small), 3) == 84.162
