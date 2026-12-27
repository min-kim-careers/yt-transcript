"""LLM logic only: summarise a transcript with the chosen AI service (whole video in one call). No web or database code."""
import json
import os
import re
import time
import urllib.error
import urllib.request
import zlib

import keys

# Services that take the same (OpenAI style) request. Addresses are fixed, so a key can only go to its own service.
# models: the default, low-cost with room for long transcripts; several (comma-separated) are tried in order. extra: settings only that service needs.
SERVICES = {
    "gemini": {"name": "Gemini", "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
               "get_key": "https://aistudio.google.com/apikey",
               "models": os.environ.get("GEMINI_MODELS", "gemini-flash-latest,gemini-flash-lite-latest"),
               "extra": {"temperature": 0.2, "max_tokens": 8000,  # room for its (low) thinking plus the answer
                         "reasoning_effort": "low"}},  # newer Gemini models can't turn thinking off
    "openai": {"name": "OpenAI", "url": "https://api.openai.com/v1/chat/completions",
               "get_key": "https://platform.openai.com/api-keys", "models": "gpt-6-luna",
               "extra": {"max_completion_tokens": 16000}},
    "claude": {"name": "Claude", "url": "https://api.anthropic.com/v1/chat/completions",
               "get_key": "https://platform.claude.com/keys/api-keys", "models": "claude-haiku-5-5",
               "extra": {"max_tokens": 16000}},
    "openrouter": {"name": "OpenRouter", "url": "https://openrouter.ai/api/v1/chat/completions",
                   "get_key": "https://openrouter.ai/settings/keys", "models": "google/gemini-3.5-flash-lite",
                   # only use hosts that support the JSON schema and don't keep the data for training
                   "extra": {"max_tokens": 16000, "provider": {"require_parameters": True, "data_collection": "deny"}}},
}
BUSY_WAITS = (10, 30)  # seconds to wait before retrying the whole list when every model is busy (HTTP 429/503)
PROMPT_VERSION = 10   # bump after changing the prompt or schema: older summaries count as stale

# The model must answer with exactly this JSON. The size limits keep answers short.
def items(count, chars=200):
    return {"type": "array", "items": {"type": "string", "maxLength": chars}, "maxItems": count}


SCHEMA = {
    "type": "object",
    "properties": {
        "relevant": {"type": "boolean"},
        "relevance_reason": {"type": "string", "maxLength": 150},
        "speakers": items(4, chars=80),
        "core_claim": {"type": "string", "maxLength": 300},
        "calls": items(5, chars=350),
        "evidence": items(5, chars=300),
        "forecasts": items(3, chars=250),
        "studies": items(2, chars=250),
        "changed_view": {"type": "string", "maxLength": 250},
        "would_change_view": items(3),
    },
    "required": ["relevant", "relevance_reason", "speakers", "core_claim", "calls", "evidence",
                 "forecasts", "studies", "changed_view", "would_change_view"],
}

PROMPT = """(removed: the owner's own prompt)"""


class Busy(Exception):
    """Rate-limited or overloaded: worth retrying later."""


def fields(prompt):
    """Field names in a prompt: the "- name: ..." lines after the "Fields:" line. "Key points" -> "key_points"."""
    after = re.split(r"(?mi)^fields:\s*$", prompt, maxsplit=1)[1:]
    names = re.findall(r"(?m)^[-*]\s*([A-Za-z][A-Za-z0-9_ ]{0,39}):", after[0] if after else "")
    return list(dict.fromkeys("_".join(n.lower().split()) for n in names))


def schema(prompt):
    """The JSON the model must answer with: the prompt's fields. Ones not in SCHEMA are lists of up to 7 items."""
    props = {n: SCHEMA["properties"].get(n) or items(7, chars=350) for n in fields(prompt)}
    return {"type": "object", "properties": props, "required": list(props)}


def version(prompt):
    """Number saved with each summary, to tell which prompt made it. An own prompt gets one from its text."""
    return PROMPT_VERSION if prompt == PROMPT else zlib.crc32(prompt.encode())


def strict(schema):
    """The schema as the other services want it: no size limits (the prompt states them), no extra fields."""
    def clean(p):
        p = {k: v for k, v in p.items() if k not in ("maxItems", "maxLength")}
        return p | {"items": clean(p["items"])} if "items" in p else p
    return schema | {"properties": {n: clean(p) for n, p in schema["properties"].items()}, "additionalProperties": False}


def service():
    """The service chosen in Settings: a key of SERVICES."""
    return keys.get("AI_SERVICE") or "gemini"


def key_name(service):
    return f"{service.upper()}_API_KEY"  # e.g. GEMINI_API_KEY


def models(service):
    """The models chosen in Settings, or the default, as comma-separated text."""
    return keys.get(f"{service.upper()}_MODEL") or SERVICES[service]["models"]


def split(models):
    return [m.strip() for m in models.split(",") if m.strip()]


def ready():
    return bool(keys.get(key_name(service())))


def ask(text, model, prompt, service, key):
    """Whole transcript in one request -> (parsed JSON answer, model name)."""
    s = SERVICES[service]
    answer = {"name": "notes", "schema": schema(prompt)}
    if service != "gemini":
        answer = {"name": "notes", "strict": True, "schema": strict(schema(prompt))}
    body = {
        "model": model,
        "messages": [{"role": "system", "content": prompt}, {"role": "user", "content": text}],
        "response_format": {"type": "json_schema", "json_schema": answer},
    } | s["extra"]
    req = urllib.request.Request(s["url"], data=json.dumps(body).encode(), headers={
        "Content-Type": "application/json", "Authorization": f"Bearer {key}", "User-Agent": "yt_transcript"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            reply = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):  # the reply can repeat part of the key, so don't pass it on
            raise RuntimeError(f"{s['name']} refused the key ({e.code})") from e
        reason = " ".join(e.read().decode(errors="replace").split())[:300]
        if e.code in (429, 502, 503, 529):  # keep the reason, e.g. quota used up vs overloaded
            raise Busy(f"{model} {e.code}: {reason[:200]}") from e
        raise RuntimeError(f"{model} {e.code}: {reason}") from e
    if not reply.get("choices"):  # OpenRouter can report an error inside a normal reply
        raise RuntimeError(f"{model}: {str(reply.get('error') or 'no answer')[:300]}")
    choice = reply["choices"][0]
    if choice.get("finish_reason") == "length":
        raise RuntimeError("answer cut off at the length limit (model probably looped)")
    if not choice["message"].get("content"):
        raise RuntimeError(f"{model} gave no answer")
    return json.loads(choice["message"]["content"]), reply.get("model", model)


def summarize(text, progress=print, prompt=PROMPT):
    """Transcript text -> (summary dict, model name). One try per model; only if all are busy, wait and
    retry the whole list. Raises Busy if all stay busy, URLError if the service can't be reached."""
    chosen = service()
    for wait in (0, *BUSY_WAITS):
        if wait:
            progress(f"{SERVICES[chosen]['name']} is busy, retrying in {wait} s…", "warn")
            time.sleep(wait)
        for model in split(models(chosen)):
            try:
                progress(f"Summarising with {model}…")
                return ask(text, model, prompt, chosen, keys.get(key_name(chosen)))
            except Busy as e:
                progress(f"Busy: {e}", "warn")
    raise Busy("all models busy")


def to_text(v, s):
    """Video row + summary dict -> the copy-paste template. Empty fields are left out;
    an irrelevant video shows only its reason, even if the model filled in more."""
    lines = [f"{v['channel']} | {v['upload_date']} | {v['title']}",
             f"Relevant: {'no' if s.get('relevant') is False else 'yes'} – {s.get('relevance_reason') or 'unclear'}"]
    if s.get("relevant") is False:
        return "\n".join(lines)
    known = [("Speakers", "speakers"), ("Core claim", "core_claim"), ("Calls", "calls"),
             ("Evidence", "evidence"), ("Forecasts", "forecasts"),
             ("Studies", "studies"),
             ("Changed view", "changed_view"), ("Would change their view", "would_change_view"),
             # only in summaries made before PROMPT_VERSION 9
             ("Key argument", "key_argument"), ("Data cited", "data_cited"),
             ("Prediction + timeframe", "predictions"), ("Speaker's recommended action", "speaker_actions")]
    # fields from the user's own prompt: "key_points" -> "Key points"
    skip = {"relevant", "relevance_reason", *(key for _, key in known)}
    if "tickers_markets" in s:  # made before PROMPT_VERSION 9: fields that were never shown
        skip |= {"tags", "tickers_markets", "unsourced_claims"}
    for label, key in known + [(k.replace("_", " ").capitalize(), k) for k in s if k not in skip]:
        val = s.get(key)
        text = "; ".join(val) if isinstance(val, list) else (val or "")
        if text:
            lines.append(f"{label}: {text}")
    return "\n".join(lines)
