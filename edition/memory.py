"""Persistent memory: what I've seen, what I rated, what I've watched or read.

Stored as one JSON file so it's easy to open and show live. Feedback is also
appended to data/feedback.csv for screenshots.
"""
import csv
import json
import re
from pathlib import Path

from .config import DATA_DIR
from .trace import now_iso

STOPWORDS = set("a an the and or of to in on for with at by from is are as its it this that "
                "new says after over into how why what who will be has have can".split())


def title_words(title):
    words = re.findall(r"[a-z0-9$]+", title.lower())
    return {w for w in words if w not in STOPWORDS}


def similar(a, b, threshold=0.5):
    """Jaccard overlap of title words, used for dedup and repeat checks."""
    wa, wb = title_words(a), title_words(b)
    if not wa or not wb:
        return False
    return len(wa & wb) / len(wa | wb) >= threshold


def norm_title(t):
    return re.sub(r"[^a-z0-9]", "", t.lower())


class Memory:
    def __init__(self, path):
        self.path = Path(path)
        if self.path.exists():
            self.data = json.loads(self.path.read_text())
        else:
            self.data = {}
        self.data.setdefault("seen", {})          # item_id -> {title, kind, topics, run_id, date}
        self.data.setdefault("feedback", [])      # list of {date, run_id, item_id, title, topics, rating}
        self.data.setdefault("watched_read", [])  # list of {title, type, date}
        self.data.setdefault("chat_id", None)

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2, ensure_ascii=False))

    # ---- reads ----
    def is_seen(self, ids, title):
        """True if any source id was delivered before, or a delivered title is very close."""
        seen = self.data["seen"]
        if any(i in seen for i in ids):
            return True
        return any(similar(title, s["title"]) for s in seen.values())

    def watched_or_read(self, title):
        t = norm_title(title)
        in_list = any(norm_title(w["title"]) == t for w in self.data["watched_read"])
        picked_before = any(s.get("kind") in ("film", "book") and norm_title(s["title"]) == t
                            for s in self.data["seen"].values())
        return in_list or picked_before

    def topic_weights(self):
        """+1 per thumbs up, -1 per thumbs down, summed per topic."""
        weights = {}
        for fb in self.data["feedback"]:
            delta = {"up": 1, "down": -1}.get(fb["rating"], 0)
            for t in fb.get("topics", []):
                weights[t] = weights.get(t, 0) + delta
        return weights

    # ---- writes ----
    def mark_seen(self, items, run_id):
        for it in items:
            for i in it["ids"]:
                self.data["seen"][i] = {"title": it["title"], "kind": it["kind"],
                                        "topics": it.get("topics", []),
                                        "run_id": run_id, "date": now_iso()[:10]}
        self.save()

    def add_feedback(self, item_id, rating, run_id=None):
        item = self.data["seen"].get(item_id, {"title": "?", "topics": [], "kind": "?"})
        row = {"date": now_iso(), "run_id": run_id, "item_id": item_id,
               "title": item["title"], "kind": item.get("kind"),
               "topics": item.get("topics", []), "rating": rating}
        self.data["feedback"].append(row)
        if rating == "seen":
            self.data["watched_read"].append({"title": item["title"], "type": item.get("kind"),
                                              "date": now_iso()[:10]})
        self.save()
        self._append_csv(row)
        return row

    def _append_csv(self, row):
        path = DATA_DIR / "feedback.csv"
        new = not path.exists()
        with open(path, "a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(row.keys()))
            if new:
                w.writeheader()
            w.writerow({**row, "topics": ";".join(row["topics"])})
