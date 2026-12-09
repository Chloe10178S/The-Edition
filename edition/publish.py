"""Publishing: turn an approved Edition into a designed PDF.

The layout lives in templates/edition.html and templates/edition.css. WeasyPrint
renders it to PDF. Only stories the editor kept or fixed are in edition["sections"],
so cut stories never reach the PDF.

    python -m edition.pipeline --bench --pdf
"""
from datetime import datetime
from pathlib import Path

import jinja2

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "editions"
SECTION_NAMES = {"tech": "Tech", "startups": "Startups", "culture": "Culture"}


def page_data(edition):
    """What the template needs: sections in order, plus the editor's numbers for the sidebar."""
    sections = [{"key": k, "name": SECTION_NAMES[k], "stories": v}
                for k, v in edition["sections"].items() if v]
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
