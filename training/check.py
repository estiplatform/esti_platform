"""Score a model on the practice sheets that were kept out of training.
Run with the backend's Python:  python check.py <model name in Ollama> <data folder>"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import ai, prompts  # noqa: E402

model, data = sys.argv[1], Path(sys.argv[2])
cfg = {**ai.DEFAULTS, "ollama_model": model}
rows = [json.loads(x) for x in (data / "check.jsonl").read_text("utf8").splitlines()]
# What makes a line right: the note it comes from, its unit, and exactly the numbers that belong to it.
numbers = lambda i: tuple(sorted(((x["value"], x["unit"]) if x["kind"] == "printed" else ("count", x["tag"]) for x in i["inputs"]), key=str))
line = lambda i: (tuple(i["evidence"][:1]), i["unit"], numbers(i) if i["formula"] else ())
work = lambda i: (tuple(i["evidence"][:1]), i["action"] == "remove")
n = dict.fromkeys(("lines wanted", "lines found", "extra lines", "lines fully right", "single questions", "single questions right", "wrong numbers given", "failed"), 0)
t = time.time()
for x in rows:
    want, sheet = json.loads(x["answer"]), x["system"] == prompts.TAKEOFF_SYSTEM
    try:
        got, _ = ai.ask(cfg, x["system"], x["user"], [], prompts.TAKEOFF_SCHEMA if sheet else prompts.QUANTITY_SCHEMA)
        if sheet:
            w, g = want["items"], [i for i in got["items"] if i["action"] != "existing"]
            n["lines wanted"] += len(w)
            n["lines found"] += len({work(i) for i in w} & {work(i) for i in g})
            n["extra lines"] += len([i for i in g if work(i) not in {work(j) for j in w}])
            n["lines fully right"] += len({line(i) for i in w} & {line(i) for i in g})
            n["wrong numbers given"] += len([i for i in g if i["formula"] and line(i) not in {line(j) for j in w}])
        else:
            n["single questions"] += 1
            right = bool(got["formula"]) == bool(want["formula"]) and (not want["formula"] or numbers(got) == numbers(want))
            n["single questions right"] += right
            n["wrong numbers given"] += bool(got["formula"]) and not right
    except (ai.BadReply, ai.AIUnavailable, KeyError, TypeError) as e:
        n["failed"] += 1
        print("failed:", str(e)[:100])
print(model, json.dumps(n), f"{time.time() - t:.0f} s")
