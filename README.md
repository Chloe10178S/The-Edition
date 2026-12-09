# The Edition

A weekly personal newspaper written by an AI newsroom and delivered on Telegram.
Two news desks (Tech, Startups & Funding) and a Culture desk draft from sources I chose;
an editor-in-chief checks every claim against its source before delivery; my feedback is
stored so each Edition gets more relevant and never repeats.

## How one Edition is made

```
Telegram theme poll
  -> collect (RSS feeds or frozen test bench) -> cluster same story -> drop already-seen (memory)
  -> rank (newest, or by my feedback in memory)
  -> Tech desk / Startups desk (Gemini, source text only)   Culture desk (TMDB + Open Library -> Gemini picks)
  -> editor (simple, or claim-by-claim + number check)
  -> Telegram delivery with 👍 / 👎 / Seen it -> memory
Every step is written to runs/<run_id>.json and data/trace_log.csv
```

| File | What it does |
|---|---|
| `edition/collect.py` | Feeds, full-text extraction, test bench loader, clustering, topic tags |
| `edition/rank.py` | Newest-first ranking, or feedback-weighted ranking |
| `edition/desks.py` | News desk and Culture desk prompts |
| `edition/editor.py` | Verification modes, injection check, number check |
| `edition/memory.py` | Seen items, feedback, watched/read list (`data/memory.json`) |
| `edition/trace.py` | Run traces (`runs/`) and the trace log CSV |
| `edition/pipeline.py` | Runs one Edition end to end |
| `bot.py` | Telegram bot |
| `eval/run_eval.py`, `eval/cases.json` | Test cases and scoring |
| `data/planted.json` | Fictional articles planted for test cases (clearly labeled, not real news) |

## Setup (macOS)

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
# PDF publishing (WeasyPrint) needs Pango. On Apple Silicon Macs:
brew install pango
echo 'export DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib' >> .venv/bin/activate
cp .env.example .env        # then fill in the keys
```

Keys needed (all free): Gemini API key (Google AI Studio), Telegram bot token (@BotFather),
TMDB API key (themoviedb.org, Settings > API). Keys live only in `.env`, which is never committed.

## Run

```
python -m scripts.make_bench                         # once: freeze this week's articles
python -m edition.pipeline --bench --theme Horror    # one Edition in the terminal
python bot.py                                        # the Telegram bot (/start, /edition, /bench, /memory)
python -m eval.run_eval --label baseline             # the 8 baseline test cases
```

## Known limitations

- Runs on my laptop: the Sunday poll only fires while `bot.py` is running.
- Paywalled outlets are headline-only by design.
- Gemini free-tier limits cap how many runs fit in a day; the code waits between calls and falls back to Flash-Lite.
