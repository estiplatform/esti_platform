// Saved data: one JSON file per document under data/db, and uploads under data/files.
// Plain files, so backing up Esti means copying the data folder.
import { mkdir, readFile, readdir, rename, rm, writeFile } from "node:fs/promises";
import { randomBytes } from "node:crypto";
import path from "node:path";

const SEG = /^(?!\.{1,2}$)[A-Za-z0-9_\-.~:@+]{1,120}$/;
const bad = m => Object.assign(new Error(m), { status: 400, code: "invalid_argument" });
const fsafe = s => s.replace(/:/g, "%3A"), unsafe = s => s.replace(/%3A/g, ":");
const merge = (a, b) => { const o = { ...a }; for (const k of Object.keys(b)) { if (k === "__proto__") continue; const x = b[k], y = o[k]; o[k] = x && y && typeof x === "object" && typeof y === "object" && !Array.isArray(x) && !Array.isArray(y) ? merge(y, x) : x; } return o; };

export function makeStore(root) {
  const DB = path.join(root, "db"), FILES = path.join(root, "files"), locks = new Map();
  const segs = (p, odd) => { const s = String(p || "").split("/"); if (!s.every(x => SEG.test(x)) || (s.length % 2 === 1) !== odd || s.length > 12) throw bad("Bad path"); return s.map(fsafe); };
  const docFile = p => path.join(DB, ...segs(p, false)) + ".json";
  // One change at a time per document.
  const lock = (k, fn) => { const n = (locks.get(k) || Promise.resolve()).catch(() => {}).then(fn); locks.set(k, n); n.catch(() => {}).finally(() => locks.get(k) === n && locks.delete(k)); return n; };
  const write = async (f, d) => { await mkdir(path.dirname(f), { recursive: true }); const t = `${f}.${randomBytes(4).toString("hex")}.tmp`; await writeFile(t, JSON.stringify(d)); for (let i = 0; ; i++) try { await rename(t, f); return; } catch (e) { if (i > 4 || !["EPERM", "EBUSY", "EACCES"].includes(e.code)) throw e; await new Promise(r => setTimeout(r, 40 * (i + 1))); } };
  const read = async f => { try { return JSON.parse(await readFile(f, "utf8")); } catch (e) { if (e.code === "ENOENT") return null; throw e; } };
  const isDoc = d => { if (!d || typeof d !== "object" || Array.isArray(d)) throw bad("A document must be an object"); };
  const fileId = id => { if (!/^[a-f0-9]{24}$/.test(id)) throw bad("Bad file id"); return path.join(FILES, id); };
  return {
    list: async c => { const dir = path.join(DB, ...segs(c, true)); let names; try { names = await readdir(dir); } catch (e) { if (e.code === "ENOENT") return []; throw e; } const out = await Promise.all(names.filter(n => n.endsWith(".json")).sort().map(async n => { const d = await read(path.join(dir, n)); return d && { ...d, id: unsafe(n.slice(0, -5)) }; })); return out.filter(Boolean); },
    put: (p, d) => { isDoc(d); const f = docFile(p); return lock(f, () => write(f, d)); },
    patch: (p, d) => { isDoc(d); const f = docFile(p); return lock(f, async () => { const old = await read(f); if (!old) throw bad("That record no longer exists"); const n = merge(old, d); await write(f, n); return n; }); },
    del: p => { const f = docFile(p); return lock(f, () => rm(f, { force: true })); },
    addFile: async (buf, name) => { const id = randomBytes(12).toString("hex"); await mkdir(FILES, { recursive: true }); await writeFile(fileId(id), buf); await writeFile(fileId(id) + ".name", String(name).slice(0, 300)); return id; },
    file: id => readFile(fileId(id)), dropFile: async id => { await rm(fileId(id), { force: true }); await rm(fileId(id) + ".name", { force: true }); }
  };
}
