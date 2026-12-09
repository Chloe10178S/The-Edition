"""Collector: pull articles from my feeds (or the frozen test bench), then group
the same story from different outlets into one cluster."""
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone

from .config import DATA_DIR, FEEDS, PAYWALLED
from collections import Counter

from .memory import STOPWORDS, similar, title_words


def article_id(url):
    return hashlib.sha1(url.encode()).hexdigest()[:10]


def clean_html(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or "")).strip()


def fetch_text(url):
    """Full article text with trafilatura. Returns (text, status)."""
    if any(p in url for p in PAYWALLED):
        return "", "headline_only"
    try:
        import trafilatura
        html = trafilatura.fetch_url(url)
        text = trafilatura.extract(html) if html else None
    except Exception:
        text = None
    if text and len(text) > 400:
        return text, "full"
    return "", "snippet"


def feed_image(e):
    """The picture the feed itself attaches to an entry, if any. No extra web requests."""
    for m in e.get("media_content", []) + e.get("media_thumbnail", []):
        if m.get("url"):
            return m["url"]
    for l in e.get("links", []):
        if l.get("type", "").startswith("image/"):
            return l.get("href")
    return None


def fetch_live(settings, trace):
    import feedparser
    articles, feed_report = [], []
    for desk, feeds in FEEDS.items():
        for source, url in feeds:
            try:
                parsed = feedparser.parse(url)
                entries = parsed.entries[: settings.articles_per_feed]
                if not entries:
                    raise ValueError(f"no entries (status {parsed.get('status')})")
            except Exception as e:
                feed_report.append({"source": source, "ok": False, "error": str(e)})
                continue
            feed_report.append({"source": source, "ok": True, "count": len(entries)})
            for e in entries:
                link = e.get("link", "")
                snippet = clean_html(e.get("summary", ""))
                text, status = ("", "snippet")
                if settings.text_mode == "full":
                    text, status = fetch_text(link)
                if any(p in link for p in PAYWALLED):
                    snippet, status = "", "headline_only"
                published = e.get("published_parsed") or e.get("updated_parsed")
                published = (datetime(*published[:6], tzinfo=timezone.utc).isoformat()
                             if published else datetime.now(timezone.utc).isoformat())
                articles.append({
                    "id": article_id(link), "desk": desk, "source": source,
                    "title": clean_html(e.get("title", "")), "url": link,
                    "published": published, "snippet": snippet[:1500],
                    "text": text, "text_status": status, "planted": False,
                    "image": feed_image(e),
                })
    trace.step("collect", mode="live", feeds=feed_report, articles=len(articles))
    return articles


def load_bench(include_real=True, planted_ids=(), real_desks=None, real_limit=None):
    """Load the frozen test bench: real saved articles plus chosen planted ones.

    Planted articles carry published_offset_hours, which places them relative to
    the newest real article so their position in the ranking is controlled.
    """
    real = []
    if include_real:
        real = json.loads((DATA_DIR / "test_bench.json").read_text())
        if real_desks:
            real = [a for a in real if a["desk"] in real_desks]
        real.sort(key=lambda a: a["published"], reverse=True)
        if real_limit is not None:
            real = real[:real_limit]
    planted_all = {a["id"]: a for a in json.loads((DATA_DIR / "planted.json").read_text())}
    newest = max((a["published"] for a in real), default=datetime.now(timezone.utc).isoformat())
    base = datetime.fromisoformat(newest)
    planted = []
    for pid in planted_ids:
        a = dict(planted_all[pid])
        a["published"] = (base + timedelta(hours=a.pop("published_offset_hours", 1))).isoformat()
        a["planted"] = True
        planted.append(a)
    return real + planted


PROMO_WORDS = ("coupon", "promo code", "promo-code", "discount code", "deals")


def is_promo(a):
    text = (a["title"] + " " + a["url"]).lower()
    return any(w in text for w in PROMO_WORDS)


def rare_words(articles, max_titles=4):
    """Words that appear in only a few titles this week, like company names (Parsec, Fieldnote).
    Common words such as "funding" or "startup" appear in many titles, so they are left out."""
    counts = Counter(w for a in articles for w in title_words(a["title"]))
    return {w for w, n in counts.items() if n <= max_titles and len(w) > 2}


def name_words(title):
    """Capitalized words in a title (Parsec, Labs, Fieldnote), lowercased for comparing."""
    return {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9&]*", title)
            if w[0].isupper() and w.lower() not in STOPWORDS}


def same_story(a, b, merge_mode, rare):
    """title: titles share enough words (v1).
    names (Experiment 1): or they share at least 2 rare, capitalized words, i.e. name the same companies."""
    if similar(a["title"], b["title"], 0.4):
        return True
    if merge_mode == "names":
        return len(name_words(a["title"]) & name_words(b["title"]) & rare) >= 2
    return False


def cluster(articles, merge_mode="title"):
    """Group articles about the same story. One cluster = one story."""
    clusters = []
    kept = [a for a in articles if not is_promo(a)]
    rare = rare_words(kept)
    for a in sorted(kept, key=lambda a: a["published"], reverse=True):
        for c in clusters:
            if c["desk"] == a["desk"] and any(same_story(a, s, merge_mode, rare) for s in c["sources"]):
                c["sources"].append(a)
                break
        else:
            clusters.append({"id": a["id"], "desk": a["desk"], "title": a["title"],
                             "published": a["published"], "sources": [a]})
    return clusters


# Keyword topics. Deterministic on purpose, so ranking changes are explainable.
TOPICS = {
    "ai": ["ai", "openai", "anthropic", "llm", "chatgpt", "gemini", "model", "agent", "machine learning"],
    "chips": ["chip", "chips", "semiconductor", "nvidia", "gpu", "tsmc", "amd", "intel", "silicon"],
    "crypto": ["crypto", "bitcoin", "ethereum", "blockchain", "token", "stablecoin", "web3", "coin"],
    "funding": ["raises", "funding", "series a", "series b", "seed", "valuation", "investors", "round"],
    "security": ["hack", "breach", "security", "ransomware", "vulnerability", "privacy"],
    "policy": ["regulation", "lawsuit", "ftc", "eu", "congress", "ban", "court", "antitrust"],
    "consumer": ["iphone", "apple", "app", "smartphone", "streaming", "netflix", "spotify"],
    "climate": ["climate", "battery", "ev", "solar", "energy", "carbon"],
    "health": ["health", "medical", "biotech", "fda", "drug"],
    "space": ["space", "rocket", "spacex", "satellite", "nasa"],
}


def tag_topics(c):
    text = " ".join([c["title"]] + [s.get("snippet", "")[:300] for s in c["sources"]]).lower()
    found = []
    for topic, words in TOPICS.items():
        if any(re.search(rf"\b{re.escape(w)}\b", text) for w in words):
            found.append(topic)
    return found or ["other"]
