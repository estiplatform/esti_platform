// Calls OpenAI with your own API key.
import OpenAI from "openai";

export const isKey = key => /^sk-(?!ant-)[\w-]{20,}$/.test(key);
export const models = () => ({ quick: process.env.ESTI_OPENAI_MODEL_QUICK || "gpt-6-luna", default: process.env.ESTI_OPENAI_MODEL || "gpt-6.2-sol", complex: process.env.ESTI_OPENAI_MODEL_COMPLEX || "gpt-6.3-astra" });

export function aiCode(e) {
  const m = String(e?.message || ""), why = `${e?.code || ""} ${e?.type || ""} ${m}`;
  if ([e?.name, e?.constructor?.name].includes("APIUserAbortError")) return { code: "cancelled" }; if (/must be verified|verify organization/i.test(why)) return { code: "need_verify" };
  if (/insufficient_quota|credit_balance_exhausted|billing_hard_limit|billing_not_active/i.test(why)) return { code: "no_credit" }; if (e?.status === 401 || e?.status === 403) return { code: "bad_key" };
  if (e?.status === 429) return { code: "rate_limited" };
  if (e?.status === 413 || /prompt is too long|too large|context_length_exceeded/i.test(why)) return { code: "prompt_too_large" }; return { code: "upstream_error", message: m.slice(0, 300) };
}
// OpenAI's Responses API. Pictures go before the text of the last question.
export function toInput(input, images) {
  const turns = typeof input === "string" ? [{ role: "user", content: input }] : input; if (!Array.isArray(turns) || !turns.length || !turns.every(t => ["user", "assistant"].includes(t?.role) && typeof t.content === "string" && t.content)) throw Object.assign(new Error("Bad input"), { status: 400 });
  const out = turns.map(t => ({ role: t.role, content: [{ type: t.role === "assistant" ? "output_text" : "input_text", text: t.content }] })), ok = ["image/jpeg", "image/png", "image/webp", "image/gif"];
  for (const i of (images || []).slice(0, 10)) if (ok.includes(i?.type) && typeof i.data === "string") out.at(-1).content.splice(-1, 0, { type: "input_image", detail: "original", image_url: `data:${i.type};base64,${i.data}` }); return out;
}
// Text written after the last search, plus the pages that were used.
export function openAnswer(output) {
  const last = output.findLastIndex(x => x.type === "web_search_call"), parts = xs => xs.filter(x => x.type === "message").flatMap(x => x.content || []), said = parts(output.slice(last + 1)), all = parts(output);
  if (all.some(c => c.type === "refusal") && !said.some(c => c.type === "output_text")) throw { code: "refused" };
  return { text: said.filter(c => c.type === "output_text").map(c => c.text).join(""), sources: all.flatMap(c => c.annotations || []).filter(a => a.type === "url_citation").map(a => ({ url: a.url, title: a.title || "" })) };
}
export async function runAI({ key, input, images, webSearch, tier, onDelta, signal, client = new OpenAI({ apiKey: key, maxRetries: 4, timeout: 20 * 60000 }) }) {
  const m = models(), body = { input: toInput(input, images), max_output_tokens: 48000, store: false, ...(webSearch ? { tools: [{ type: "web_search" }], max_tool_calls: 10 } : {}) }; let sent = false;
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
