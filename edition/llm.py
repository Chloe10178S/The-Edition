"""One place where The Edition talks to Gemini.

Every call is rate-limited, logged to the trace (system prompt, prompt, raw reply),
and falls back to the smaller model when the free-tier limit is hit.
"""
import json
import time

from .trace import Timer


class LLMUnavailable(Exception):
    pass


_last_call = [0.0]
_client = [None]


def _get_client(api_key):
    if _client[0] is None:
        from google import genai
        _client[0] = genai.Client(api_key=api_key)
    return _client[0]


def _wait(settings):
    gap = settings.seconds_between_calls - (time.time() - _last_call[0])
    if gap > 0:
        time.sleep(gap)
    _last_call[0] = time.time()


def _call(settings, model, system, prompt):
    from google.genai import types
    client = _get_client(settings.gemini_api_key)
    config = types.GenerateContentConfig(
        system_instruction=system,
        response_mime_type="application/json",
        temperature=0.2,
    )
    resp = client.models.generate_content(model=model, contents=prompt, config=config)
    return resp.text or ""


def ask_json(settings, trace, step, system, prompt):
    """Send one prompt, return the parsed JSON reply. Raises LLMUnavailable if every try fails."""
    if not settings.gemini_api_key:
        raise LLMUnavailable("GEMINI_API_KEY is not set")
    errors = []
    for model in (settings.model, settings.fallback_model):
        for attempt in range(2):
            _wait(settings)
            with Timer() as t:
                try:
                    text = _call(settings, model, system, prompt)
                    err = None
                except Exception as e:  # network, quota, bad model name
                    text, err = "", f"{type(e).__name__}: {e}"
            trace.llm(step, model, system, prompt, text, t.seconds, err)
            if err:
                errors.append(err)
                if "429" in err or "RESOURCE_EXHAUSTED" in err or "404" in err:
                    break  # quota or unknown model: go to the fallback model
                continue
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                errors.append(f"bad JSON from {model}")
    raise LLMUnavailable("; ".join(errors))
