// Esti on your computer. It only listens on this machine, never on your network.
import express from "express";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { makeStore } from "./store.js";
import { aiCode, isKey, models, runAI } from "./ai.js";

const here = path.dirname(fileURLToPath(import.meta.url)), root = path.join(here, "..");
try { process.loadEnvFile(path.join(root, ".env")); } catch { /* .env is optional */ }

export function createApp({ data = path.resolve(root, process.env.ESTI_DATA || "data"), dist = path.join(root, "dist"), ai = runAI } = {}) {
  mkdirSync(data, { recursive: true }); const store = makeStore(data), cfg = path.join(data, "config.json"), app = express();
  const saved = () => { try { return JSON.parse(readFileSync(cfg, "utf8")).keys?.openai || ""; } catch { return ""; } }, save = k => writeFileSync(cfg, JSON.stringify({ keys: k ? { openai: k } : {} }), { mode: 0o600 });
  const key = () => process.env.OPENAI_API_KEY || saved(), status = () => ({ ai: !!key(), models: models() });
  const wrap = fn => (q, s, n) => Promise.resolve(fn(q, s)).catch(n);
  app.disable("x-powered-by");
  // Other websites open in your browser must not reach this server.
  app.use((q, s, n) => { const local = h => /^(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$/.test(h || ""); let o = q.headers.origin; try { o = o && new URL(o).host; } catch { o = "bad"; } if (!local(q.headers.host) || (o && !local(o)) || q.headers["sec-fetch-site"] === "cross-site" && q.path.startsWith("/api")) return s.status(403).json({ code: "forbidden", message: "Esti only answers on this computer." }); n(); });
  app.get("/api/status", (q, s) => s.json(status()));
  app.post("/api/key", express.json({ limit: "10kb" }), (q, s) => { const k = String(q.body?.key || "").trim(); if (!isKey(k)) return s.status(400).json({ code: "bad_format", message: "That does not look like an OpenAI API key. It starts with sk-." }); save(k); s.json(status()); });
  app.delete("/api/key", (q, s) => { save(""); s.json(status()); });
  app.get("/api/db", wrap(async (q, s) => s.json(await store.list(q.query.c)))); const json = express.json({ limit: "20mb" });
  app.put("/api/db", json, wrap(async (q, s) => { await store.put(q.query.p, q.body); s.json({ ok: true }); })); app.patch("/api/db", json, wrap(async (q, s) => s.json(await store.patch(q.query.p, q.body)))); app.delete("/api/db", wrap(async (q, s) => { await store.del(q.query.p); s.json({ ok: true }); }));
  app.post("/api/files", express.raw({ type: "application/octet-stream", limit: "400mb" }), wrap(async (q, s) => { if (!Buffer.isBuffer(q.body)) return s.status(400).json({ message: "The file was empty." }); s.json({ id: await store.addFile(q.body, decodeURIComponent(q.headers["x-file-name"] || "file")) }); }));
  app.get("/api/files/:id", wrap(async (q, s) => { let b; try { b = await store.file(q.params.id); } catch (e) { if (e.code !== "ENOENT") throw e; return s.status(404).json({ message: "This file is no longer in the data folder. Add it again." }); } s.set({ "content-type": "application/octet-stream", "x-content-type-options": "nosniff" }).send(b); })); app.delete("/api/files/:id", wrap(async (q, s) => { await store.dropFile(q.params.id); s.json({ ok: true }); }));
  app.post("/api/ai", express.json({ limit: "80mb" }), wrap(async (q, s) => {
    if (!key()) return s.status(400).json({ code: "no_key", message: "Add your OpenAI API key on the Settings page." }); const ctl = new AbortController(); s.on("close", () => s.writableEnded || ctl.abort()); s.set({ "content-type": "application/x-ndjson", "cache-control": "no-store" });
    const line = o => s.writableEnded || s.destroyed || s.write(JSON.stringify(o) + "\n"), beat = setInterval(() => s.writableEnded || s.destroyed || s.write("\n"), 15000);
    try { const r = await ai({ ...q.body, key: key(), signal: ctl.signal, onDelta: d => line({ delta: d }) }); line({ done: true, ...r }); } catch (e) { if (!ctl.signal.aborted) console.error("AI:", e?.message || e?.code); line({ error: e?.code && !e.status && !e.name ? { code: e.code } : aiCode(e) }); } finally { clearInterval(beat); s.end(); }
  }));
  app.use("/api", (q, s) => s.status(404).json({ message: "Not found" }));
  if (existsSync(dist)) { app.use(express.static(dist)); app.use((q, s) => s.sendFile(path.join(dist, "index.html"))); } else app.use((q, s) => s.status(503).send("Run npm run build first, or use npm run dev."));
  app.use((e, q, s, n) => { if (s.headersSent) return n(e); if (!e.status || e.status >= 500) console.error(e); s.status(e.status || 500).json({ code: e.code === "invalid_argument" ? e.code : "server", message: e.status < 500 ? e.message : "The server could not finish that. See its window for details." }); });
  return app;
}
if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const port = Number(process.env.PORT) || 4310; const srv = createApp().listen(port, "127.0.0.1", () => console.log(`\n  Esti is running at http://localhost:${port}\n  Keep this window open. Press Ctrl+C to stop.\n`));
  srv.on("error", e => { console.error(e.code === "EADDRINUSE" ? `Port ${port} is already in use. Esti may already be running, or set another PORT in the .env file.` : e); process.exit(1); });
}
