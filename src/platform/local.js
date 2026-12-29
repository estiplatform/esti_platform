// Backend when Esti runs on your computer: the small server in /server.
import { parseJson } from "./json.js";
const subs = new Set(), cache = new Map(), col = p => p.split("/").slice(0, -1).join("/"), idOf = p => p.split("/").pop();
async function api(path, o = {}) {
  let r; try { r = await fetch("/api/" + path, o); } catch (e) { if (e?.name === "AbortError") throw { code: "cancelled" }; throw { code: "offline" }; }
  if (!r.ok) { const j = await r.json().catch(() => ({})); throw { code: j.code || "server", message: j.message || "The Esti server reported a problem." }; } return r;
}
const send = (method, p, d) => api("db?p=" + encodeURIComponent(p), { method, headers: { "content-type": "application/json" }, body: d === undefined ? undefined : JSON.stringify(d) });
const fire = c => { const m = cache.get(c); if (m) subs.forEach(s => s.c === c && queueMicrotask(() => subs.has(s) && s.next([...m.values()], true))); };
const change = (p, fn) => { const m = cache.get(col(p)); if (m) { fn(m, idOf(p)); fire(col(p)); } };
const b64 = blob => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(",")[1]); r.onerror = no; r.readAsDataURL(blob); });
async function ask(input, { signal, images, webSearch, tier, onText } = {}) {
  const pics = images ? await Promise.all(images.map(async b => ({ type: b.type, data: await b64(b) }))) : [], r = await api("ai", { method: "POST", signal, headers: { "content-type": "application/json" }, body: JSON.stringify({ input, images: pics, webSearch: !!webSearch, tier: tier || "default" }) });
  const rd = r.body.getReader(), dec = new TextDecoder(); let buf = "", text = "", done = null;
  try { for (;;) { const { value, done: end } = await rd.read(); if (end) break; buf += dec.decode(value, { stream: true }); const ls = buf.split("\n"); buf = ls.pop(); for (const l of ls) { if (!l.trim()) continue; const m = JSON.parse(l); if (m.error) throw m.error; if (m.delta) { text += m.delta; onText?.(text); } if (m.done) done = m; } } }
  catch (e) { if (e?.name === "AbortError") throw { code: "cancelled" }; throw e?.code ? e : { code: "upstream_error" }; }
  if (!done) throw { code: "upstream_error" }; return done;
}
export const platform = {
  name: "local", saved: true, storesExcel: true, models: null,
  provider: "anthropic", keys: {},
  take(s) { Object.assign(this, { models: s.models, provider: s.provider, keys: s.keys }); Object.assign(this.ai, { ready: s.ai, images: s.ai ? 7 : 0, web: s.ai }); return s; },
  async init() { try { this.take(await (await api("status")).json()); } catch { this.saved = false; this.down = true; } },
  async setKey(key) { return this.take(await (await api("key", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ key }) })).json()); },
  async dropKey(p) { return this.take(await (await api("key?provider=" + p, { method: "DELETE" })).json()); },
  async setProvider(provider) { return this.take(await (await api("provider", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ provider }) })).json()); },
  put: async (p, d) => { await send("PUT", p, d); change(p, (m, id) => m.set(id, { ...d, id })); }, patch: async (p, d) => { const x = await (await send("PATCH", p, d)).json(); change(p, (m, id) => m.set(id, { ...x, id })); }, del: async p => { await send("DELETE", p); change(p, (m, id) => m.delete(id)); },
  list: async c => (await api("db?c=" + encodeURIComponent(c))).json(),
  watch(c, next, error) { const s = { c, next }; subs.add(s); this.list(c).then(ds => { cache.set(c, new Map(ds.map(d => [d.id, d]))); fire(c); }).catch(e => error?.(e)); return () => subs.delete(s); },
  upload: async (blob, name) => (await (await api("files", { method: "POST", headers: { "content-type": "application/octet-stream", "x-file-name": encodeURIComponent(name || "file") }, body: blob })).json()).id,
  fileBytes: async id => new Uint8Array(await (await api("files/" + id)).arrayBuffer()), dropFile: async id => { if (id) await api("files/" + id, { method: "DELETE" }).catch(() => {}); },
  async save(filename, data) { const a = document.createElement("a"), u = URL.createObjectURL(data); a.href = u; a.download = filename; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(u), 60000); return true; },
  ai: { ready: false, images: 0, web: false, json: async (input, o) => parseJson((await ask(input, o)).text), text: ask }
};
