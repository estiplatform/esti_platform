import json
import os
import sqlite3
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("ESTI_DATA", ROOT / "data"))
DATA.mkdir(parents=True, exist_ok=True)
_local = threading.local()

SCHEMA = """
create table if not exists projects(id integer primary key, name text not null, brief text default '', insurance real default 0.05,
  markup real default 0.20, escalation real default 0, created text default current_timestamp);
create table if not exists files(id integer primary key, project_id int not null references projects(id) on delete cascade,
  path text, name text, kind text, pages int default 0, note text default '');
create table if not exists pages(id integer primary key, project_id int not null references projects(id) on delete cascade,
  file_id int not null references files(id) on delete cascade, idx int, drawing int, sheet text default '', title text default '',
  discipline text default '', scales text default '[]', text text default '', src text default 'text', w real, h real,
  state text default '', read_by text default '', error text default '', rejected text default '[]');
create table if not exists items(id integer primary key, project_id int not null references projects(id) on delete cascade,
  page_id int, division text, description text, unit text, qty real, formula text default '', inputs text default '[]',
  evidence text default '[]', status text, reasons text default '[]', source text, note text default '', ref text default '',
  waste real default 0, labour real, material real, rate_src text default '', reviewed int default 0, repeat_of int, shape text default '');
create table if not exists queries(id integer primary key, project_id int not null references projects(id) on delete cascade,
  item_id int, page_id int, question text, why text default '', answer text default '', done int default 0);
create table if not exists facts(id integer primary key, project_id int not null references projects(id) on delete cascade,
  label text, value text, quote text, page_id int, boxes text);
create table if not exists subs(project_id int not null references projects(id) on delete cascade, division text, name text default '',
  amount real, primary key(project_id, division));
create table if not exists rates(id integer primary key, description text, unit text, labour real, material real, year int, source text);
create table if not exists settings(key text primary key, value text);
create index if not exists ix_pages on pages(project_id, drawing);
create index if not exists ix_items on items(project_id);
"""
JSON_COLS = {"scales", "inputs", "evidence", "reasons", "rejected", "boxes"}


def db():
    c = getattr(_local, "c", None)
    if c is None:
        c = sqlite3.connect(DATA / "esti.db", timeout=30, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("pragma journal_mode=wal")
        c.execute("pragma foreign_keys=on")
        _local.c = c
    return c


# Columns added since the first version. Existing databases get them on the next start.
ADDED = [("pages", "standing", "text default 'current'"), ("pages", "replaced_by", "int"), ("pages", "picked", "int default 0"),
         ("items", "aside", "text default ''"),
         ("queries", "kind", "text default ''"), ("queries", "key", "text default ''")]
# Lines that count: not taken from a sheet that was replaced or repeated, and not set aside (see tidy.py).
VIEWS = """
drop view if exists live_items;
create view live_items as select i.* from items i left join pages p on p.id=i.page_id
  where (i.page_id is null or p.id is null or p.standing='current') and i.aside in ('','keep');
drop view if exists live_queries;
create view live_queries as select q.* from queries q left join pages p on p.id=q.page_id
  where (q.page_id is null or p.id is null or p.standing='current' or q.kind='revision')
  and not exists(select 1 from items i where i.id=q.item_id and i.aside not in ('','keep'));
"""


def init():
    db().executescript(SCHEMA)
    for table, col, kind in ADDED:
        if col not in {r["name"] for r in db().execute(f"pragma table_info({table})")}:
            db().execute(f"alter table {table} add column {col} {kind}")
    db().executescript(VIEWS)
    db().execute("update pages set state='' where state in ('queued','reading')")


def _row(r):
    d = dict(r)
    for k in JSON_COLS & d.keys():
        d[k] = json.loads(d[k] or "[]")
    if d.get("shape"):
        d["shape"] = json.loads(d["shape"])
    return d


def rows(sql, *a):
    return [_row(r) for r in db().execute(sql, a)]


def one(sql, *a):
    r = db().execute(sql, a).fetchone()
    return _row(r) if r else None


def _enc(v):
    return json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v


def insert(table, **v):
    return db().execute(f"insert into {table}({','.join(v)}) values({','.join('?' * len(v))})", [_enc(x) for x in v.values()]).lastrowid


def update(table, id, **v):
    if v:
        db().execute(f"update {table} set {','.join(k + '=?' for k in v)} where id=?", [*[_enc(x) for x in v.values()], id])


def settings():
    from .ai import DEFAULTS
    saved = {r["key"]: r["value"] for r in rows("select * from settings")}
    out = {**DEFAULTS, "openrouter_key": "", **saved}
    out["openrouter_key"] = out["openrouter_key"] or os.environ.get("OPENROUTER_API_KEY", "").strip()  # one saved in Settings wins over .env
    return out
