"""One place where The Edition talks to Gemini.

Every call is rate-limited, logged to the trace (system prompt, prompt, raw reply),
and falls back to the smaller model when the free-tier limit is hit.
"""
import json
import re
import time

from .trace import Timer


class LLMUnavailable(Exception):
    pass


_last_call = [0.0]
_client = [None]


def _get_client(settings):
    if _client[0] is None:
        from google import genai
        from google.genai import types
        # Without a timeout a slow reply can hang the whole run (this happened on the first run).
        _client[0] = genai.Client(api_key=settings.gemini_api_key,
                                  http_options=types.HttpOptions(timeout=settings.llm_timeout_seconds * 1000))
    return _client[0]


def _wait(settings):
    gap = settings.seconds_between_calls - (time.time() - _last_call[0])
    if gap > 0:
        time.sleep(gap)
    _last_call[0] = time.time()


def _call(settings, model, system, prompt):
    from google.genai import types
    client = _get_client(settings)
    config = types.GenerateContentConfig(system_instruction=system, temperature=0.2)
    if not model.startswith("gemma"):  # Gemma models don't offer JSON mode, so we parse their text
        config.response_mime_type = "application/json"
    resp = client.models.generate_content(model=model, contents=prompt, config=config)
    return resp.text or ""


def _parse_json(text):
    """JSON mode returns clean JSON; other models may wrap it in ```json fences or prose."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise
        return json.loads(m.group(0))


def ask_json(settings, trace, step, system, prompt, models=None):
    """Send one prompt, return the parsed JSON reply. Raises LLMUnavailable if every try fails.
    models: which models to try, in order. Default: the main model, then the fallback."""
    if not settings.gemini_api_key:
        raise LLMUnavailable("GEMINI_API_KEY is not set")
    errors = []
    for model in models or (settings.model, settings.fallback_model):
        for attempt in range(2):
            _wait(settings)
            print(f"  [llm] {step}: asking {model} (try {attempt + 1}) ...", flush=True)
            with Timer() as t:
                try:
                    text = _call(settings, model, system, prompt)
                    err = None
                except Exception as e:  # network, quota, bad model name
                    text, err = "", f"{type(e).__name__}: {e}"
            trace.llm(step, model, system, prompt, text, t.seconds, err)
            print(f"  [llm] {step}: {'ERROR ' + err[:120] if err else 'ok'} ({t.seconds:.1f}s)", flush=True)
            if err:
                errors.append(err)
                if any(k in err for k in ("429", "RESOURCE_EXHAUSTED", "404", "Timeout", "timed out", "DEADLINE_EXCEEDED")):
                    break  # quota, unknown model or too slow: go to the fallback model
                continue
            try:
                return _parse_json(text)
            except json.JSONDecodeError:
                errors.append(f"bad JSON from {model}")
    raise LLMUnavailable("; ".join(errors))
