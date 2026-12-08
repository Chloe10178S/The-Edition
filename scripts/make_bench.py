"""Freeze this week's real articles into data/test_bench.json.

Run once:  python -m scripts.make_bench
After that, every test and experiment uses the same saved articles.
"""
import json
from collections import Counter

from edition import collect
from edition.config import DATA_DIR, Settings
from edition.trace import Trace

if __name__ == "__main__":
    s = Settings(label="make_bench", text_mode="full", articles_per_feed=8)
    t = Trace(s)
    arts = collect.fetch_live(s, t)
    for step in t.steps:
        for f in step.get("feeds", []):
            print(("OK  " if f["ok"] else "FAIL"), f["source"], f.get("count", f.get("error")))
    (DATA_DIR / "test_bench.json").write_text(json.dumps(arts, indent=2, ensure_ascii=False))
    print(f"\nSaved {len(arts)} articles:", dict(Counter(a["desk"] for a in arts)),
          dict(Counter(a["text_status"] for a in arts)))
