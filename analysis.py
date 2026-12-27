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
PROMPT_VERSION = 11   # bump after changing PROMPT: summaries made with the old one count as stale

# The default prompt. Users can replace it in Settings. The "Fields:" lines also define the JSON the model must return.
PROMPT = """You summarise a video for someone who has no time to watch it, so they can stay up to date and decide whether to watch it in full.

The video's date, channel and title come before the transcript.

Rules:
- Only report what is said. No opinions or advice of your own.
- Convert relative dates ("next year", "by spring") to calendar dates using the video date. If the video date is "not given", keep the speaker's words.
- Keep names in their original script. Name who makes each claim. Don't credit a guest's or quoted source's view to the host.
- Copy numbers exactly, in their original units.
- Never guess or fill in. If a field has nothing, leave it empty.
- One item per point. Ignore ads, sponsorships, greetings and channel promotion. Write in English.

Fields:
- relevant: true if the video has news, facts, advice or arguments worth knowing. False if it is mostly promotion, small talk or a teaser. If false, leave all fields except relevance_reason empty.
- relevance_reason: one short line saying why.
- speakers: up to 4, each a name, and host or guest.
- main_point: up to 1, the main message in one or two sentences.
- key_points: up to 7, most important first, each understandable without the video.
- facts_and_figures: up to 5 specific numbers, dates or findings, each with its source if stated.
- what_to_do: up to 4 steps or recommendations the speaker gives.
- coming_up: up to 3 upcoming events, releases or predictions, each with its date if stated."""


class Busy(Exception):
    """Rate-limited or overloaded: worth retrying later."""


def field_lines(prompt):
    """{name: what to extract} from the "- name: ..." lines after the "Fields:" line. "Key points" -> "key_points"."""
    after = re.split(r"(?mi)^fields:\s*$", prompt, maxsplit=1)[1:]
    lines = re.findall(r"(?m)^[-*]\s*([A-Za-z][A-Za-z0-9_ ]{0,39}):(.*)", after[0] if after else "")
    return {"_".join(name.lower().split()): ask for name, ask in lines}


def schema(prompt):
    """The JSON the model must answer with: the prompt's fields, each a list. "up to 5" in a line sets its limit."""
    props = {}
    for name, ask in field_lines(prompt).items():
        limit = re.search(r"up to (\d{1,2})\b", ask, re.IGNORECASE)
        props[name] = {"type": "array", "items": {"type": "string", "maxLength": 350}, "maxItems": int(limit[1]) if limit else 7}
    # these two decide which summaries go to GitHub
    props |= {"relevant": {"type": "boolean"}, "relevance_reason": {"type": "string", "maxLength": 150}}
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


# old summaries: labels that differ from the field name
LABELS = {"would_change_view": "Would change their view", "predictions": "Prediction + timeframe",
          "speaker_actions": "Speaker's recommended action"}


def to_text(v, s):
    """Video row + summary dict -> the copy-paste template. Empty fields are left out;
    an irrelevant video shows only its reason, even if the model filled in more."""
    lines = [f"{v['channel']} | {v['upload_date']} | {v['title']}",
             f"Relevant: {'no' if s.get('relevant') is False else 'yes'} – {s.get('relevance_reason') or 'unclear'}"]
    if s.get("relevant") is False:
        return "\n".join(lines)
    hidden = {"relevant", "relevance_reason"}
    if "tickers_markets" in s:  # an old summary: fields that were never shown
        hidden |= {"tags", "tickers_markets", "unsourced_claims"}
    for key, val in s.items():
        if key in hidden:
            continue
        label = LABELS.get(key) or key.replace("_", " ").capitalize()  # "key_points" -> "Key points"
        text = "; ".join(val) if isinstance(val, list) else (val or "")
        if text:
            lines.append(f"{label}: {text}")
    return "\n".join(lines)
