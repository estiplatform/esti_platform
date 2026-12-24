"""Wait until the weights are complete and Esti is not reading drawings, then free the graphics card and train."""
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

root = Path(__file__).resolve().parents[1]
T = root / ".tools" / "train"
SIZE = {"model.safetensors-00001-of-00002.safetensors": 5329398688, "model.safetensors-00002-of-00002.safetensors": 3990429408}


def get(url, body=None):
    r = urllib.request.Request(url, json.dumps(body).encode() if body else None, {"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=60).read())


def busy():
    try:
        return any((p["job"] or {}).get("running") for p in get("http://127.0.0.1:8020/api/projects"))
    except OSError:
        return False  # the app is closed


end, quiet = time.time() + 5 * 3600, 0
while quiet < 4:  # free for a full minute
    if time.time() > end:
        sys.exit("Esti stayed busy for five hours, so nothing was trained")
    ready = all((T / "base" / n).exists() and (T / "base" / n).stat().st_size == s for n, s in SIZE.items())
    quiet = quiet + 1 if ready and not busy() else 0
    time.sleep(15)
print("card is free", time.strftime("%H:%M"), flush=True)
try:
    get("http://127.0.0.1:11435/api/generate", {"model": "qwen3.5:4b", "keep_alive": 0})  # comes back by itself when next needed
except OSError:
    pass
time.sleep(8)
sys.exit(subprocess.call([T / "venv" / "Scripts" / "python.exe", root / "training" / "train.py", T / "base", T / "data", T / "out", *sys.argv[1:]]))
