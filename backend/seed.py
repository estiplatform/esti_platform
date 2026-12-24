"""Load the downloaded Drive data: past estimates become the price list, each tender folder becomes a project."""
import sys
from pathlib import Path

from app import pipeline, rates
from app.main import _add_rates
from app.store import DATA, insert, one

src = Path(sys.argv[1]) if len(sys.argv) > 1 else DATA / "drive"
for f in sorted(src.glob("*.xlsx")):
    print(f.name, _add_rates(rates.parse_estimate(f)), "rates")
for d in sorted(p for p in src.iterdir() if p.is_dir()):
    if one("select id from projects where name=?", d.name):
        continue
    pid = insert("projects", name=d.name)
    for f in sorted(d.rglob("*")):
        if f.is_file():
            pipeline.add_file(pid, f, f.relative_to(d).as_posix())
    print("project", pid, d.name)
