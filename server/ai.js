// Calls Claude or OpenAI with your own API key.
import Anthropic from "@anthropic-ai/sdk";
import OpenAI from "openai";

export const PROVIDERS = ["anthropic", "openai"];
// OpenAI keys start with sk- too, so the Anthropic prefix is checked first.
export const providerOf = key => /^sk-ant-[\w-]{20,}$/.test(key) ? "anthropic" : /^sk-(?!ant-)[\w-]{20,}$/.test(key) ? "openai" : null;
export const models = (provider = "anthropic") => provider === "openai" ? { quick: process.env.ESTI_OPENAI_MODEL_QUICK || "gpt-6-luna", default: process.env.ESTI_OPENAI_MODEL || "gpt-6.2-sol", complex: process.env.ESTI_OPENAI_MODEL_COMPLEX || "gpt-6.3-astra" } : ({ quick: process.env.ESTI_MODEL_QUICK || "claude-haiku-5-5", default: process.env.ESTI_MODEL || "claude-sonnet-5-6", complex: process.env.ESTI_MODEL_COMPLEX || "claude-opus-5-6" });
const MAX = 32000;

export function aiCode(e) {
  const m = String(e?.message || ""), why = `${e?.code || ""} ${e?.type || ""} ${m}`;
  if ([e?.name, e?.constructor?.name].includes("APIUserAbortError")) return { code: "cancelled" }; if (/must be verified|verify organization/i.test(why)) return { code: "need_verify" };
  if (/insufficient_quota|credit_balance_exhausted|billing_hard_limit|billing_not_active/i.test(why)) return { code: "no_credit" }; if (e?.status === 401 || e?.status === 403) return { code: "bad_key" };
  if (e?.status === 400 && /credit balance/i.test(m)) return { code: "no_credit" }; if (e?.status === 429 || e?.status === 529) return { code: "rate_limited" };
  if (e?.status === 413 || /prompt is too long|too large|context_length_exceeded/i.test(why)) return { code: "prompt_too_large" }; return { code: "upstream_error", message: m.slice(0, 300) };
}
export function toMessages(input, images) {
  const turns = typeof input === "string" ? [{ role: "user", content: input }] : input; if (!Array.isArray(turns) || !turns.length || !turns.every(t => ["user", "assistant"].includes(t?.role) && typeof t.content === "string" && t.content)) throw Object.assign(new Error("Bad input"), { status: 400 });
  const out = turns.map(t => ({ role: t.role, content: [{ type: "text", text: t.content }] })); const ok = ["image/jpeg", "image/png", "image/webp", "image/gif"];
  for (const i of (images || []).slice(0, 10)) if (ok.includes(i?.type) && typeof i.data === "string") out.at(-1).content.splice(-1, 0, { type: "image", source: { type: "base64", media_type: i.type, data: i.data } }); return out;
}
// Text written after the last search, plus the pages that were found.
export function answer(content) {
  const last = content.findLastIndex(b => b.type === "web_search_tool_result"), text = content.slice(last + 1).filter(b => b.type === "text").map(b => b.text).join(""), sources = [];
  for (const b of content) if (b.type === "web_search_tool_result" && Array.isArray(b.content)) for (const r of b.content) if (r.url) sources.push({ url: r.url, title: r.title || "" }); return { text, sources };
}
export const runAI = o => o.provider === "openai" ? runOpenAI(o) : runClaude(o);
export async function runClaude({ key, input, images, webSearch, tier, onDelta, signal, client = new Anthropic({ apiKey: key, maxRetries: 4 }) }) {
  const messages = toMessages(input, images), m = models("anthropic"), model = m[tier] || m.default, tools = webSearch ? [{ type: "web_search_20250305", name: "web_search", max_uses: 10 }] : undefined, all = [];
  for (let round = 0; round < 6; round++) {
    const s = client.messages.stream({ model, max_tokens: MAX, messages, ...(tools ? { tools } : {}) }, { signal }); if (!webSearch) s.on("text", t => onDelta?.(t));
    const r = await s.finalMessage(); all.push(...r.content); if (r.stop_reason === "pause_turn") { messages.push({ role: "assistant", content: r.content }); continue; }
    if (r.stop_reason === "refusal") throw { code: "refused" }; return { ...answer(all), truncated: r.stop_reason === "max_tokens" };
  }
  return { ...answer(all), truncated: true };
}

// OpenAI's Responses API. The same questions and pictures go in, the same shape of answer comes out.
export function toOpenAI(input, images) {
  return toMessages(input, images).map(t => ({ role: t.role, content: t.content.map(c => c.type === "image" ? { type: "input_image", detail: "original", image_url: `data:${c.source.media_type};base64,${c.source.data}` } : { type: t.role === "assistant" ? "output_text" : "input_text", text: c.text }) }));
}
export function openAnswer(output) {
  const last = output.findLastIndex(x => x.type === "web_search_call"), parts = xs => xs.filter(x => x.type === "message").flatMap(x => x.content || []), said = parts(output.slice(last + 1)), all = parts(output);
  if (all.some(c => c.type === "refusal") && !said.some(c => c.type === "output_text")) throw { code: "refused" };
  return { text: said.filter(c => c.type === "output_text").map(c => c.text).join(""), sources: all.flatMap(c => c.annotations || []).filter(a => a.type === "url_citation").map(a => ({ url: a.url, title: a.title || "" })) };
}
export async function runOpenAI({ key, input, images, webSearch, tier, onDelta, signal, client = new OpenAI({ apiKey: key, maxRetries: 4, timeout: 20 * 60000 }) }) {
  const m = models("openai"), body = { input: toOpenAI(input, images), max_output_tokens: 48000, store: false, ...(webSearch ? { tools: [{ type: "web_search" }], max_tool_calls: 10 } : {}) }; let sent = false;
  const ask = async model => {
    if (!webSearch && onDelta) try {
      let done = null; for await (const e of await client.responses.create({ ...body, model, stream: true }, { signal })) { if (e.type === "response.output_text.delta") { sent = true; onDelta(e.delta); } else if (["response.completed", "response.incomplete", "response.failed"].includes(e.type)) done = e.response; else if (e.type === "error") throw e; }
      if (done) return done; throw new Error("The answer ended early");
    } catch (e) { if (sent || !/verif/i.test(String(e?.message))) throw e; } // Some accounts may only use the model without live text.
    return client.responses.create({ ...body, model }, { signal });
  };
  let r; const want = m[tier] || m.default;
  try { r = await ask(want); } catch (e) { if (sent || want === m.default || !(e?.code === "model_not_found" || [403, 404].includes(e?.status))) throw e; r = await ask(m.default); } // The largest model is not open to every account.
  if (r.status === "failed") throw Object.assign(new Error(r.error?.message || "Failed"), { status: 500, code: r.error?.code }); if (r.incomplete_details?.reason === "content_filter") throw { code: "refused" };
  return { ...openAnswer(r.output || []), truncated: r.status === "incomplete" };
}
