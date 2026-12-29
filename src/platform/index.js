// Esti runs in two places with the same code: inside Claude, or on your own computer.
import * as claude from "./claude.js";
import * as local from "./local.js";
export const inClaude = !!window.claude?.use;
export const platform = (inClaude ? claude : local).platform;

// Keeps writes to one document in order, and retries a brief outage once.
const chain = new Map(), clean = o => JSON.parse(JSON.stringify(o));
const queue = (p, fn) => { const n = (chain.get(p) || Promise.resolve()).catch(() => {}).then(async () => { try { return await fn(); } catch (e) { if (e?.code !== "unavailable") throw e; await new Promise(r => setTimeout(r, 900)); return fn(); } }); chain.set(p, n); n.catch(() => {}).finally(() => chain.get(p) === n && chain.delete(p)); return n; };
export const put = (p, d) => queue(p, () => platform.put(p, clean(d)));
export const patch = (p, d) => queue(p, () => platform.patch(p, clean(d)));
export const del = p => queue(p, () => platform.del(p));
export const newId = () => [...crypto.getRandomValues(new Uint8Array(10))].map(b => "abcdefghijkmnpqrstuvwxyz23456789"[b & 31]).join("");
