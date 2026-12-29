// Reads one JSON value out of an answer that may have a sentence or a code fence around it.
export function parseJson(text) {
  const tries = [text, /```(?:json)?\s*([\s\S]*?)```/.exec(text)?.[1], text.slice(text.search(/[[{]/), Math.max(text.lastIndexOf("}"), text.lastIndexOf("]")) + 1)];
  for (const t of tries) if (t) try { return JSON.parse(t.trim()); } catch { /* try the next form */ }
  throw { code: "invalid_json", text };
}
