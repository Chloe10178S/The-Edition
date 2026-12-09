"""Orchestration for one Edition: collect -> dedupe -> rank -> desks -> editor -> edition.

Run it without Telegram:
    python -m edition.pipeline --theme Psychological --bench
"""
import argparse
import json
import random
from datetime import datetime

from . import collect, desks, editor, rank
from .config import Settings, THEMES
from .llm import LLMUnavailable
from .memory import Memory
from .trace import Trace


def apply_tamper(stories, tamper, trace):
    """Test hook for the planted-number probe: change a summary before the editor sees it."""
    for s in stories:
        if tamper["match"].lower() in s["title"].lower() and tamper["find"] in s["summary"]:
            s["summary"] = s["summary"].replace(tamper["find"], tamper["replace"])
            trace.step("tamper", item_id=s["item_id"], find=tamper["find"], replace=tamper["replace"])


def run_edition(theme, settings=None, articles=None, use_culture_cache=False):
    settings = settings or Settings()
    if theme == "Surprise me":
        theme = random.choice(THEMES)
    trace = Trace(settings)
    print(f"Run {trace.run_id} started (editor={settings.editor_mode}, ranking={settings.ranking_mode}, merge={settings.merge_mode})", flush=True)
    try:
        return _run(theme, settings, articles, use_culture_cache, trace)
    except BaseException as e:  # includes Ctrl+C: keep the partial trace so the run can be inspected
        trace.step("aborted", error=f"{type(e).__name__}: {e}")
        print(f"Run aborted. Partial trace saved to {trace.save()}", flush=True)
        raise


def _run(theme, settings, articles, use_culture_cache, trace):
    memory = Memory(settings.memory_path)
    trace.step("start", theme=theme, label=settings.label, merge=settings.merge_mode)

    if articles is None:
        articles = collect.fetch_live(settings, trace)
    else:
        trace.step("collect", mode="bench", articles=len(articles),
                   planted=[a["id"] for a in articles if a.get("planted")])

    clusters = collect.cluster(articles, settings.merge_mode)
    for c in clusters:
        c["topics"] = collect.tag_topics(c)
    # log every merged article's own headline and link, so a wrong merge can be spotted
    trace.step("cluster", clusters=[{"id": c["id"], "title": c["title"],
                                     "sources": [s["source"] for s in c["sources"]],
                                     "articles": [{"source": s["source"], "title": s["title"], "url": s.get("url")}
                                                  for s in c["sources"]]}
                                    for c in clusters if len(c["sources"]) > 1])

    fresh, dropped = [], []
    for c in clusters:
        (dropped if memory.is_seen([s["id"] for s in c["sources"]], c["title"]) else fresh).append(c)
    trace.step("dedupe_memory", memory_read="seen", dropped=[c["title"] for c in dropped])

    edition = {"run_id": trace.run_id, "theme": theme, "date": datetime.now().strftime("%A, %B %d"),
               "label": settings.label, "sections": {}, "notes": [], "cut": []}

    for desk in ("tech", "startups"):
        if desk not in settings.desks:
            continue
        ranked = rank.rank([c for c in fresh if c["desk"] == desk], memory, settings.ranking_mode, trace, desk)
        top = ranked[: settings.stories_per_desk]
        try:
            stories = desks.news_desk(desk, top, settings, trace)
        except LLMUnavailable as e:
            edition["notes"].append(f"The {desk} desk could not run this week ({e}).")
            trace.step("desk_failed", desk=desk, error=str(e))
            continue
        if settings.tamper:
            apply_tamper(stories, settings.tamper, trace)
        stories = editor.review(stories, top, settings, trace)
        kept = [s for s in stories if s["verdict"] != "cut"]
        edition["cut"] += [s for s in stories if s["verdict"] == "cut"]
        edition["sections"][desk] = kept
        if len(kept) < settings.stories_per_desk:
            edition["notes"].append(
                f"Quiet week on the {desk.title()} desk: {len(kept)} verified "
                f"stor{'y' if len(kept) == 1 else 'ies'} instead of {settings.stories_per_desk}.")

    if "culture" in settings.desks:
        try:
            edition["sections"]["culture"] = desks.culture_desk(theme, memory, settings, trace, use_culture_cache)
        except (LLMUnavailable, Exception) as e:
            edition["notes"].append(f"The Culture desk could not run this week ({e}).")
            trace.step("desk_failed", desk="culture", error=str(e))

    rows = []
    for desk, items in edition["sections"].items():
        for s in items:
            rows.append({"desk": desk, "item_id": s["item_id"], "title": s["title"],
                         "sources": "; ".join(l["source"] for l in s["links"]),
                         "editor_verdict": s.get("verdict", "n/a"), "editor_reason": s.get("reason", ""),
                         "injection_flag": s.get("injection_flag", False), "delivered": True})
    for s in edition["cut"]:
        rows.append({"desk": s["desk"], "item_id": s["item_id"], "title": s["title"],
                     "sources": "; ".join(l["source"] for l in s["links"]),
                     "editor_verdict": "cut", "editor_reason": s.get("reason", ""),
                     "injection_flag": s.get("injection_flag", False), "delivered": False})
    trace.log_rows(rows)
    edition["trace_file"] = str(trace.save(edition))
    return edition


def delivered_items(edition):
    return [s for items in edition["sections"].values() for s in items]


def to_text(edition):
    """Plain-text version for the terminal."""
    out = [f"THE EDITION | {edition['date']} | Culture theme: {edition['theme']} | run {edition['run_id']}"]
    names = {"tech": "TECH", "startups": "STARTUPS & FUNDING", "culture": "CULTURE"}
    for desk, items in edition["sections"].items():
        out.append(f"\n== {names[desk]} ==")
        for s in items:
            out.append(f"* {s['headline']}\n  {s['summary']}\n  " +
                       " | ".join(f"{l['source']}: {l['url']}" for l in s["links"]))
    for n in edition["notes"]:
        out.append(f"\nNote: {n}")
    return "\n".join(out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--theme", default="Psychological")
    ap.add_argument("--bench", action="store_true", help="use the frozen test bench instead of live feeds")
    ap.add_argument("--pdf", action="store_true", help="also save the Edition as a designed PDF in editions/")
    args = ap.parse_args()
    arts = collect.load_bench() if args.bench else None
    ed = run_edition(args.theme, Settings(), arts, use_culture_cache=args.bench)
    print(to_text(ed))
    print(f"\nTrace: {ed['trace_file']}")
    if args.pdf:
        from .publish import to_pdf  # imported here so tests and evals don't need WeasyPrint
        print(f"PDF: {to_pdf(ed)}")
