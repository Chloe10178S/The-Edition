"""Observability: every run gets a run_id and one JSON file in runs/.

The JSON holds each step in order: what came in, what the model was sent,
what it replied, what the editor decided, and what memory was read or written.
data/trace_log.csv gets one row per story per run for quick screenshots.
"""
import csv
import json
import time
import uuid
from datetime import datetime, timezone

from .config import DATA_DIR, RUNS_DIR


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Trace:
    def __init__(self, settings):
        self.run_id = uuid.uuid4().hex[:8]
        self.started = now_iso()
        self.settings = settings.public()
        self.steps = []

    def step(self, name, **data):
        self.steps.append({"t": now_iso(), "step": name, **data})

    def llm(self, step, model, system, prompt, reply, seconds, error=None):
        self.steps.append({
            "t": now_iso(), "step": f"llm:{step}", "model": model,
            "system": system, "prompt": prompt, "reply": reply,
            "seconds": round(seconds, 2), "error": error,
        })

    def save(self, edition=None):
        RUNS_DIR.mkdir(exist_ok=True)
        path = RUNS_DIR / f"{self.run_id}.json"
        with open(path, "w") as f:
            json.dump({"run_id": self.run_id, "started": self.started,
                       "settings": self.settings, "steps": self.steps,
                       "edition": edition}, f, indent=2, ensure_ascii=False)
        return path

    def log_rows(self, rows):
        """Append one row per story to data/trace_log.csv."""
        DATA_DIR.mkdir(exist_ok=True)
        path = DATA_DIR / "trace_log.csv"
        fields = ["run_id", "date", "label", "desk", "item_id", "title", "sources",
                  "editor_verdict", "editor_reason", "injection_flag", "delivered"]
        new = not path.exists()
        with open(path, "a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
            if new:
                w.writeheader()
            for r in rows:
                w.writerow({"run_id": self.run_id, "date": self.started[:10],
                            "label": self.settings.get("label"), **r})


class Timer:
    def __enter__(self):
        self.start = time.time()
        return self

    def __exit__(self, *exc):
        self.seconds = time.time() - self.start
