"""The model on this computer, through Ollama. OpenRouter is optional and off unless a person turns it on."""
import base64
import json
import re
import threading
import time

import httpx

OPENROUTER = "https://openrouter.ai/api/v1/chat/completions"
DEFAULTS = {
    "openrouter_models": "nvidia/nemotron-3.5-super-vl:free, google/gemma-4-31b-it:free",
    "ollama_url": "http://127.0.0.1:11435",
    "ollama_model": "qwen3.5:4b",
    "provider_order": "ollama",
}
_rest = {}  # model -> time it may be tried again
_lock = threading.Lock()


class AIUnavailable(RuntimeError):
    """No model can answer now. Stop the run."""


class BadReply(RuntimeError):
    """Models answered, but with nothing usable. Skip this sheet and carry on."""


def _split(s):
    return [x.strip() for x in (s or "").split(",") if x.strip()]


def candidates(cfg):
    out = []
    for p in _split(cfg["provider_order"]):
        if p == "openrouter" and cfg.get("openrouter_key"):
            out += [("openrouter", m) for m in _split(cfg["openrouter_models"])]
        elif p == "ollama" and cfg.get("ollama_model"):
            out.append(("ollama", cfg["ollama_model"]))
    return out


def is_local(cfg):
    c = candidates(cfg)
    return bool(c) and all(p == "ollama" for p, _ in c)


def parse_json(text):
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b <= a:
        raise ValueError("no JSON in the reply")
    try:
        return json.loads(text[a:b + 1])
    except json.JSONDecodeError:
        # The reply was cut off at the length limit. Keep the items that are complete.
        items, dec, at = [], json.JSONDecoder(), text.find("[", a)
        while at != -1:
            at = text.find("{", at)
            if at == -1:
                break
            try:
                obj, at = dec.raw_decode(text, at)
                items.append(obj)
            except json.JSONDecodeError:
                break
        if not items or not text[a:].lstrip("{ \n").startswith('"items"'):
            raise ValueError("the reply was cut off")
        return {"items": [i for i in items if "description" in i], "queries": []}


def _call(provider, model, cfg, system, prompt, images, schema):
    if provider == "ollama":
        r = httpx.post(cfg["ollama_url"].rstrip("/") + "/api/chat", timeout=600, json={
            "model": model, "stream": False, "think": False, "format": schema, "keep_alive": "10m",
            "options": {"temperature": 0, "num_ctx": 16384, "num_predict": 3500},
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": prompt, **({"images": [base64.b64encode(images[0]).decode()]} if images else {})}]})
        r.raise_for_status()
        return r.json()["message"]["content"]
    content = [{"type": "text", "text": prompt}] + [
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(i).decode()}} for i in images]
    r = httpx.post(OPENROUTER, timeout=300,
                   headers={"Authorization": f"Bearer {cfg['openrouter_key']}"},
                   json={"model": model, "temperature": 0, "max_tokens": 32000,
                         "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
                         "response_format": {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}}})
    r.raise_for_status()
    body = r.json()
    if "choices" not in body:
        raise ValueError(str(body.get("error", body))[:200])
    return body["choices"][0]["message"]["content"]


def ask(cfg, system, prompt, images, schema):
    """Returns (parsed JSON, 'provider/model')."""
    options = candidates(cfg)
    if not options:
        raise AIUnavailable("No AI model is set up. Check Settings.")
    problems = []
    for provider, model in options:
        key = f"{provider}/{model}"
        with _lock:
            if _rest.get(key, 0) > time.time():
                problems.append(f"{model}: free limit reached, resting")
                continue
        for attempt in range(2):
            try:
                return parse_json(_call(provider, model, cfg, system, prompt, images, schema)), key
            except httpx.HTTPStatusError as e:
                code = e.response.status_code
                if code == 429:
                    daily = re.search(r"per ?day|daily", e.response.text, re.I)
                    with _lock:
                        _rest[key] = time.time() + (3600 if daily else 65)
                    problems.append(f"{model}: free limit reached")
                elif code in (400, 401, 403) and re.search(r"api.?key|auth", e.response.text, re.I):
                    problems.append(f"{model}: the API key was not accepted")
                else:
                    if code >= 500 and attempt == 0:
                        time.sleep(4)
                        continue
                    problems.append(f"{model}: error {code}")
                break
            except (ValueError, KeyError, IndexError, TypeError):
                if attempt == 0:
                    continue
                problems.append(f"{model}: the reply could not be read")
            except httpx.HTTPError as e:
                problems.append(f"{model}: " + ("not running" if isinstance(e, httpx.ConnectError) else "no reply"))
                break
    raise (BadReply if any("could not be read" in p for p in problems) else AIUnavailable)("; ".join(dict.fromkeys(problems)))
