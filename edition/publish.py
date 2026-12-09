"""Publishing: turn an approved Edition into a designed PDF.

The layout lives in templates/edition.html and templates/edition.css. WeasyPrint
renders it to PDF. Only stories the editor kept or fixed are in edition["sections"],
so cut stories never reach the PDF.

    python -m edition.pipeline --bench --pdf
"""
import html
import re
from datetime import datetime
from pathlib import Path

import jinja2
import requests

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "editions"
SECTION_NAMES = {"tech": "Tech", "startups": "Startups", "culture": "Culture"}


def page_image(url):
    """The preview image a page shares on social media (its og:image tag), or None.
    Used when the feed or catalog gave no image, e.g. saved test-bench articles."""
    try:
        r = requests.get(url, timeout=6, headers={"User-Agent": "Mozilla/5.0 (TheEdition PDF)"})
        m = (re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)', r.text)
             or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image', r.text))
        return html.unescape(m.group(1)) if m else None
    except requests.RequestException:
        return None


def culture_image(item):
    """Poster or cover straight from the catalog APIs, using the id the Culture desk saved."""
    item_id = item.get("item_id", "")
    try:
        if item_id.startswith("tmdb"):
            from .config import Settings
            r = requests.get(f"https://api.themoviedb.org/3/movie/{item_id[4:]}", timeout=6,
                             params={"api_key": Settings().tmdb_api_key})
            poster = r.json().get("poster_path")
            return f"https://image.tmdb.org/t/p/w342{poster}" if poster else None
        if item_id.startswith("ol"):
            r = requests.get(f"https://openlibrary.org/works/{item_id[2:]}.json", timeout=6)
            covers = [c for c in r.json().get("covers", []) if c and c > 0]
            return f"https://covers.openlibrary.org/b/id/{covers[0]}-M.jpg" if covers else None
    except (requests.RequestException, ValueError):
        return None
    return None


def add_missing_images(sections):
    for sec in sections:
        for st in sec["stories"]:
            if st.get("image"):
                continue
            if sec["key"] == "culture":
                st["image"] = culture_image(st)
            elif st.get("links"):
                st["image"] = page_image(st["links"][0]["url"])


def page_data(edition):
    """What the template needs: sections in order, plus the editor's numbers for the sidebar."""
    sections = [{"key": k, "name": SECTION_NAMES[k], "stories": v}
                for k, v in edition["sections"].items() if v]
    add_missing_images(sections)
    news = [s for sec in sections if sec["key"] != "culture" for s in sec["stories"]]
    return {
        "date": datetime.now().strftime("%A, %B %-d, %Y"),
        "theme": edition["theme"], "run": edition["run_id"],
        "sections": sections, "notes": edition["notes"],
        "checked": len(news) + len(edition["cut"]),
        "fixed": sum(1 for s in news if s.get("verdict") == "fix"),
        "cut": len(edition["cut"]),
    }


def short(text, limit):
    """Fit a summary in its box: keep whole sentences up to `limit` characters."""
    if len(text) <= limit:
        return text
    cut = text[:limit].rfind(". ")
    return text[:cut + 1] if cut > 0 else text[:limit].rsplit(" ", 1)[0] + "…"


def to_html(edition):
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(ROOT / "templates"), autoescape=True)
    env.filters["short"] = short
    return env.get_template("edition.html").render(ed=page_data(edition))


def to_pdf(edition):
    from weasyprint import HTML  # imported here so the rest of the project runs without it
    OUT_DIR.mkdir(exist_ok=True)
    path = OUT_DIR / f"{datetime.now():%Y-%m-%d}_{edition['run_id']}.pdf"
    HTML(string=to_html(edition), base_url=str(ROOT)).write_pdf(path)
    return path


if __name__ == "__main__":
    # Rebuild the PDF for a past run without calling any model:
    #   python -m edition.publish runs/<run_id>.json
    import json
    import sys
    saved = json.loads(Path(sys.argv[1]).read_text())
    print(f"PDF: {to_pdf(saved['edition'])}")
