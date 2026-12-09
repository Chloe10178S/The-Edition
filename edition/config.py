"""Settings for one run of The Edition.

Values come from .env, and the eval script can override any of them per run
(for example editor_mode="off") without touching the file.
"""
import os
from dataclasses import dataclass, field, asdict
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
RUNS_DIR = ROOT / "runs"

THEMES = ["Psychological", "Horror", "Philosophical"]

# Feeds per desk. A feed that fails is skipped and noted in the trace.
FEEDS = {
    "tech": [
        ("The Verge", "https://www.theverge.com/rss/index.xml"),
        ("Wired", "https://www.wired.com/feed/rss"),
        ("TechCrunch", "https://techcrunch.com/feed/"),
    ],
    "startups": [
        ("TechCrunch Venture", "https://techcrunch.com/category/venture/feed/"),
        ("Crunchbase News", "https://news.crunchbase.com/feed/"),
        ("Y Combinator", "https://www.ycombinator.com/blog/rss/"),
    ],
}

# Outlets whose full text we never try to fetch.
PAYWALLED = ["bloomberg.com", "wsj.com", "ft.com", "theinformation.com"]


@dataclass
class Settings:
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    model: str = os.getenv("GEMINI_MODEL", "gemini-flash-latest")
    fallback_model: str = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-flash-lite-latest")
    # Grader for eval scores. Empty = same models as the desks. A different model
    # (e.g. gemma-4-31b-it) avoids a model grading its own writing.
    judge_model: str = os.getenv("JUDGE_MODEL", "")
    judge_fallback_model: str = os.getenv("JUDGE_FALLBACK_MODEL", "gemma-4-26b-a4b-it")
    tmdb_api_key: str = os.getenv("TMDB_API_KEY", "")
    telegram_token: str = os.getenv("TELEGRAM_TOKEN", "")

    editor_mode: str = os.getenv("EDITOR_MODE", "simple")     # off | simple | claims
    ranking_mode: str = os.getenv("RANKING_MODE", "newest")   # newest | memory
    merge_mode: str = os.getenv("MERGE_MODE", "title")        # title | names  (Experiment 1)
    text_mode: str = os.getenv("TEXT_MODE", "full")           # full | snippet
    seconds_between_calls: float = float(os.getenv("SECONDS_BETWEEN_CALLS", "6"))
    llm_timeout_seconds: int = int(os.getenv("LLM_TIMEOUT_SECONDS", "60"))

    stories_per_desk: int = 4
    picks_per_type: int = 3
    articles_per_feed: int = 10
    max_chars_per_article: int = 6000

    desks: list = field(default_factory=lambda: ["tech", "startups", "culture"])
    memory_path: str = str(DATA_DIR / "memory.json")
    label: str = "live"          # shows up in the trace, e.g. "baseline" or "exp1"
    tamper: dict = None          # test hook: edit a desk summary before the editor sees it

    def public(self):
        """Settings without secrets, safe to write into a trace file."""
        d = asdict(self)
        for k in ("gemini_api_key", "tmdb_api_key", "telegram_token"):
            d[k] = "set" if d[k] else ""
        return d
