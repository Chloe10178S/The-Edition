"""The Edition's Telegram bot (long polling, so it runs from a laptop with no public URL).

Commands:
  /start          register this chat
  /edition        theme poll, then a live Edition
  /bench          theme poll, then an Edition from the frozen test bench (for demos and tests)
  /memory         show what memory holds right now
Sunday 9:00 (Los Angeles time) the bot sends the theme poll by itself.
"""
import asyncio
import html
import logging
from datetime import time
from zoneinfo import ZoneInfo

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

from edition import collect
from edition.config import Settings, THEMES
from edition.memory import Memory
from edition.pipeline import delivered_items, run_edition
from edition.publish import to_pdf

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("edition")
# httpx logs every request URL, and Telegram URLs contain the bot token, so keep it quiet
logging.getLogger("httpx").setLevel(logging.WARNING)
settings = Settings()

SECTION_NAMES = {"tech": "TECH", "startups": "STARTUPS & FUNDING", "culture": "CULTURE"}


def theme_keyboard(source):
    buttons = [InlineKeyboardButton(t, callback_data=f"theme|{source}|{t}") for t in THEMES + ["Surprise me"]]
    return InlineKeyboardMarkup([buttons[:2], buttons[2:]])


def feedback_keyboard(run_id, item):
    row = [InlineKeyboardButton("👍", callback_data=f"fb|{run_id}|{item['item_id']}|up"),
           InlineKeyboardButton("👎", callback_data=f"fb|{run_id}|{item['item_id']}|down")]
    if item["kind"] in ("film", "book"):
        row.append(InlineKeyboardButton("Seen it", callback_data=f"fb|{run_id}|{item['item_id']}|seen"))
    return InlineKeyboardMarkup([row])


def item_html(item):
    links = " · ".join(f'<a href="{html.escape(l["url"])}">{html.escape(l["source"])}</a>' for l in item["links"])
    return f"<b>{html.escape(item['headline'])}</b>\n{html.escape(item['summary'])}\n{links}"


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mem = Memory(settings.memory_path)
    mem.data["chat_id"] = update.effective_chat.id
    mem.save()
    await update.message.reply_text(
        "Welcome to The Edition. Every Sunday at 9am I'll ask for a culture theme and send your Edition.\n"
        "/edition runs one now from live feeds, /bench runs one from the test bench, /memory shows what I remember.")


async def ask_theme(update: Update, context: ContextTypes.DEFAULT_TYPE, source="live"):
    await update.message.reply_text("This week's culture theme?", reply_markup=theme_keyboard(source))


async def bench(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await ask_theme(update, context, source="bench")


async def sunday_poll(context: ContextTypes.DEFAULT_TYPE):
    chat_id = Memory(settings.memory_path).data.get("chat_id")
    if chat_id:
        await context.bot.send_message(chat_id, "Good morning. This week's culture theme?",
                                       reply_markup=theme_keyboard("live"))


async def theme_chosen(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    _, source, theme = query.data.split("|", 2)
    await query.edit_message_text(f"Theme: {theme}. The newsroom is writing your Edition, this takes a few minutes.")
    articles = collect.load_bench() if source == "bench" else None
    edition = await asyncio.to_thread(run_edition, theme, settings, articles, source == "bench")
    await send_edition(context, query.message.chat_id, edition)
    Memory(settings.memory_path).mark_seen(delivered_items(edition), edition["run_id"])


async def send_edition(context, chat_id, edition):
    """Send the designed PDF, then one short message per story with its feedback buttons.
    If the PDF can't be made, fall back to the full text version."""
    try:
        pdf = to_pdf(edition)
    except Exception as e:
        log.warning("PDF failed, sending text instead: %s", e)
        return await send_edition_text(context, chat_id, edition)
    try:
        # a PDF upload can take longer than Telegram's 5 second default on a slow network
        with open(pdf, "rb") as f:
            await context.bot.send_document(chat_id, f, filename=pdf.name,
                                            caption=f"THE EDITION · {edition['date']} · Theme: {edition['theme']}",
                                            read_timeout=60, write_timeout=60)
    except Exception as e:
        log.warning("PDF upload failed, sending text instead: %s", e)
        return await send_edition_text(context, chat_id, edition)
    await context.bot.send_message(chat_id, "Rate this week's stories. Your ratings shape next week's Edition.")
    for desk, items in edition["sections"].items():
        for item in items:
            await context.bot.send_message(
                chat_id, f"<b>{SECTION_NAMES[desk]}</b> · {html.escape(item['headline'])}", parse_mode="HTML",
                reply_markup=feedback_keyboard(edition["run_id"], item))


async def send_edition_text(context, chat_id, edition):
    await context.bot.send_message(
        chat_id, f"<b>THE EDITION</b> · {edition['date']} · Culture theme: {html.escape(edition['theme'])}",
        parse_mode="HTML")
    for desk, items in edition["sections"].items():
        if not items:
            continue
        await context.bot.send_message(chat_id, f"<b>{SECTION_NAMES[desk]}</b>", parse_mode="HTML")
        for item in items:
            await context.bot.send_message(chat_id, item_html(item), parse_mode="HTML",
                                           reply_markup=feedback_keyboard(edition["run_id"], item),
                                           disable_web_page_preview=True)
    footer = edition["notes"] + [f"Editor cut {len(edition['cut'])} unverified stor"
                                 f"{'y' if len(edition['cut']) == 1 else 'ies'}. Run {edition['run_id']}."]
    await context.bot.send_message(chat_id, "\n".join(footer))


async def feedback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    _, run_id, item_id, rating = query.data.split("|")
    row = Memory(settings.memory_path).add_feedback(item_id, rating, run_id)
    log.info("feedback saved: %s", row)
    label = {"up": "👍 saved", "down": "👎 saved", "seen": "Added to your watched/read list"}[rating]
    await query.answer(label)
    await query.edit_message_reply_markup(InlineKeyboardMarkup([[InlineKeyboardButton(label, callback_data="noop")]]))


async def show_memory(update: Update, context: ContextTypes.DEFAULT_TYPE):
    mem = Memory(settings.memory_path)
    weights = mem.topic_weights()
    await update.message.reply_text(
        f"Seen items: {len(mem.data['seen'])}\nRatings: {len(mem.data['feedback'])}\n"
        f"Topic weights: {weights or 'none yet'}\n"
        f"Watched/read: {', '.join(w['title'] for w in mem.data['watched_read'][-10:]) or 'none yet'}")


def main():
    # wait up to 10 seconds for Telegram instead of the 5 second default (slow networks)
    app = Application.builder().token(settings.telegram_token).read_timeout(10).write_timeout(10).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("edition", ask_theme))
    app.add_handler(CommandHandler("bench", bench))
    app.add_handler(CommandHandler("memory", show_memory))
    app.add_handler(CallbackQueryHandler(theme_chosen, pattern=r"^theme\|"))
    app.add_handler(CallbackQueryHandler(feedback, pattern=r"^fb\|"))
    app.add_handler(CallbackQueryHandler(lambda u, c: u.callback_query.answer(), pattern=r"^noop$"))
    # days: 0 = Sunday in python-telegram-bot v20+
    app.job_queue.run_daily(sunday_poll, time=time(9, 0, tzinfo=ZoneInfo("America/Los_Angeles")), days=(0,))
    log.info("The Edition bot is running. Press Ctrl+C to stop.")
    app.run_polling()


if __name__ == "__main__":
    main()
