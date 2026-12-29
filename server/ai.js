// Calls Claude with your own Anthropic API key.
import Anthropic from "@anthropic-ai/sdk";

export const models = () => ({ quick: process.env.ESTI_MODEL_QUICK || "claude-haiku-5-5", default: process.env.ESTI_MODEL || "claude-sonnet-5-6", complex: process.env.ESTI_MODEL_COMPLEX || "claude-opus-5-6" });
const MAX = 32000;

export function aiCode(e) {
  const m = String(e?.message || "");
  if (e?.name === "APIUserAbortError") return { code: "cancelled" }; if (e?.status === 401 || e?.status === 403) return { code: "bad_key" };
  if (e?.status === 400 && /credit balance/i.test(m)) return { code: "no_credit" }; if (e?.status === 429 || e?.status === 529) return { code: "rate_limited" };
  if (e?.status === 413 || /prompt is too long|too large/i.test(m)) return { code: "prompt_too_large" }; return { code: "upstream_error", message: m.slice(0, 300) };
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
export async function runAI({ key, input, images, webSearch, tier, onDelta, signal, client = new Anthropic({ apiKey: key, maxRetries: 4 }) }) {
  const messages = toMessages(input, images), m = models(), model = m[tier] || m.default, tools = webSearch ? [{ type: "web_search_20250305", name: "web_search", max_uses: 10 }] : undefined, all = [];
  for (let round = 0; round < 6; round++) {
    const s = client.messages.stream({ model, max_tokens: MAX, messages, ...(tools ? { tools } : {}) }, { signal }); if (!webSearch) s.on("text", t => onDelta?.(t));
    const r = await s.finalMessage(); all.push(...r.content); if (r.stop_reason === "pause_turn") { messages.push({ role: "assistant", content: r.content }); continue; }
    if (r.stop_reason === "refusal") throw { code: "refused" }; return { ...answer(all), truncated: r.stop_reason === "max_tokens" };
  }
  return { ...answer(all), truncated: true };
}
