"""Public Google Drive folders, read without an account."""
import html
import re

import httpx

UA = {"User-Agent": "Mozilla/5.0"}


def folder_id(url):
    m = re.search(r"(?:folders/|[?&]id=)([\w-]{20,})", url) or re.fullmatch(r"\s*([\w-]{20,})\s*", url)
    if not m:
        raise ValueError("That does not look like a Google Drive folder link")
    return m[1]


def listing(fid):
    r = httpx.get("https://drive.google.com/embeddedfolderview", params={"id": fid}, headers=UA, timeout=40, follow_redirects=True)
    if r.status_code != 200:
        raise ValueError("The folder could not be opened. Set its sharing to “Anyone with the link”.")
    out = []
    for m in re.finditer(r'<a href="([^"]+)"[^>]*>(.*?)flip-entry-title">([^<]*)<', r.text, re.S):
        url, name = html.unescape(m[1]), html.unescape(m[3])
        f, d = re.search(r"/folders/([\w-]+)", url), re.search(r"/d/([\w-]+)|[?&]id=([\w-]+)", url)
        if f:
            out.append({"id": f[1], "name": name, "folder": True})
        elif d:
            out.append({"id": d[1] or d[2], "name": name, "folder": False})
    return out


def walk(fid, prefix="", depth=0):
    for e in listing(fid):
        if e["folder"]:
            if depth < 5:
                yield from walk(e["id"], prefix + e["name"] + "/", depth + 1)
        else:
            yield e["id"], prefix + e["name"]


def download(file_id, dest):
    with httpx.stream("GET", "https://drive.usercontent.google.com/download", headers=UA, timeout=300, follow_redirects=True,
                      params={"id": file_id, "export": "download", "confirm": "t"}) as r:
        r.raise_for_status()
        if "text/html" in r.headers.get("content-type", ""):
            raise ValueError("Google Drive would not release this file")
        with open(dest, "wb") as f:
            for b in r.iter_bytes(1 << 20):
                f.write(b)
