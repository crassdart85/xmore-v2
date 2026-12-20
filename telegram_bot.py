"""
Xmore Telegram Bot — Weekly Tadawul Report Delivery

Sends the Arabic weekly report to a Telegram channel and handles
basic subscriber interactions.

Setup:
    1. Create a bot via @BotFather on Telegram
    2. Create a channel and add the bot as admin
    3. Set environment variables:
       TELEGRAM_BOT_TOKEN=your_bot_token
       TELEGRAM_CHANNEL_ID=@your_channel_name or -100xxxxxxxxxx

Usage:
    # Send the latest report
    python telegram_bot.py --send-latest

    # Send a specific report file
    python telegram_bot.py --send data/reports/weekly_2026-12-17.txt

    # Run as bot (listens for commands)
    python telegram_bot.py --run
"""

import argparse
import asyncio
import logging
import os
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHANNEL_ID = os.getenv("TELEGRAM_CHANNEL_ID", "")

# Same folder the weekly generator and KSA site use
REPORTS_DIR = Path(__file__).resolve().parent / "data" / "reports"


# ── Message Formatting ────────────────────────────────────────────────────────

def split_message(text: str, max_length: int = 4096) -> list[str]:
    """
    Split a long message into chunks that fit Telegram's 4096-char limit.
    Splits on section boundaries (##) when possible.
    """
    if len(text) <= max_length:
        return [text]

    chunks = []
    sections = text.split("\n## ")

    current_chunk = ""
    for i, section in enumerate(sections):
        # Re-add the ## prefix (except for the first chunk which has the header)
        if i > 0:
            section = "## " + section

        if len(current_chunk) + len(section) + 1 > max_length:
            if current_chunk:
                chunks.append(current_chunk.strip())
            current_chunk = section
        else:
            current_chunk += ("\n" if current_chunk else "") + section

    if current_chunk.strip():
        chunks.append(current_chunk.strip())

    return chunks


def format_for_telegram(report_md: str) -> str:
    """
    Light formatting adjustments for Telegram's Markdown.
    Telegram uses a subset of Markdown — keep it simple.
    """
    # Telegram MarkdownV2 is finicky; use HTML parse mode instead
    # For now, the report is already in readable Markdown format
    # which renders well enough in Telegram with parse_mode=Markdown
    return report_md


# ── Send Functions ────────────────────────────────────────────────────────────

async def send_report_to_channel(report_text: str) -> bool:
    """Send a report to the configured Telegram channel."""
    if not TELEGRAM_BOT_TOKEN:
        logger.error("TELEGRAM_BOT_TOKEN not set")
        return False
    if not TELEGRAM_CHANNEL_ID:
        logger.error("TELEGRAM_CHANNEL_ID not set")
        return False

    try:
        from telegram import Bot
        from telegram.constants import ParseMode

        bot = Bot(token=TELEGRAM_BOT_TOKEN)

        chunks = split_message(report_text)
        logger.info(f"📤 Sending report in {len(chunks)} message(s) to {TELEGRAM_CHANNEL_ID}")

        for i, chunk in enumerate(chunks):
            try:
                await bot.send_message(
                    chat_id=TELEGRAM_CHANNEL_ID,
                    text=chunk,
                    parse_mode=ParseMode.MARKDOWN,
                    disable_web_page_preview=True,
                )
            except Exception:
                # Fallback: send without Markdown parsing if it fails
                logger.warning(f"Markdown parse failed for chunk {i+1}, sending as plain text")
                await bot.send_message(
                    chat_id=TELEGRAM_CHANNEL_ID,
                    text=chunk,
                    disable_web_page_preview=True,
                )

            # Small delay between chunks to avoid rate limiting
            if i < len(chunks) - 1:
                await asyncio.sleep(1)

        logger.info("✅ Report sent successfully")
        return True

    except ImportError:
        logger.error("python-telegram-bot not installed. Run: pip install python-telegram-bot")
        return False
    except Exception as e:
        logger.error(f"Failed to send report: {e}")
        return False


async def send_latest_report() -> bool:
    """Find and send the most recent report."""
    if not REPORTS_DIR.exists():
        logger.error(f"Reports directory not found: {REPORTS_DIR}")
        return False

    reports = sorted(REPORTS_DIR.glob("weekly_*.txt"), reverse=True)
    if not reports:
        logger.error("No reports found")
        return False

    latest = reports[0]
    logger.info(f"📄 Latest report: {latest.name}")

    report_text = latest.read_text(encoding="utf-8")
    return await send_report_to_channel(report_text)


# ── Bot Commands (interactive mode) ──────────────────────────────────────────

async def cmd_start(update, context):
    """Handle /start command."""
    welcome = (
        "مرحباً! 👋\n\n"
        "أنا بوت إكسمور للتحليل الأسبوعي للسوق السعودي.\n\n"
        "📊 /report — أحدث تقرير أسبوعي\n"
        "ℹ️ /about — عن المنصة\n\n"
        "تابع قناتنا للحصول على التقارير الأسبوعية تلقائياً."
    )
    await update.message.reply_text(welcome)


async def cmd_report(update, context):
    """Handle /report command — send latest report to the user."""
    if not REPORTS_DIR.exists():
        await update.message.reply_text("لا تتوفر تقارير حالياً. يرجى المحاولة لاحقاً.")
        return

    reports = sorted(REPORTS_DIR.glob("weekly_*.txt"), reverse=True)
    if not reports:
        await update.message.reply_text("لا تتوفر تقارير حالياً.")
        return

    report_text = reports[0].read_text(encoding="utf-8")
    chunks = split_message(report_text)

    for chunk in chunks:
        try:
            await update.message.reply_text(
                chunk,
                parse_mode="Markdown",
                disable_web_page_preview=True,
            )
        except Exception:
            await update.message.reply_text(chunk, disable_web_page_preview=True)


async def cmd_about(update, context):
    """Handle /about command."""
    about = (
        "📊 *إكسمور — محلل السوق السعودي بالذكاء الاصطناعي*\n\n"
        "تقارير تحليلية أسبوعية آلية عن سوق تداول السعودي.\n\n"
        "• تحليل فني للأسهم الرئيسية\n"
        "• أداء القطاعات والمؤشرات\n"
        "• مستويات الدعم والمقاومة\n\n"
        "⚠️ هذا تحليل آلي وليس توصية استثمارية.\n\n"
        "🔗 المزيد: xmore.app"
    )
    await update.message.reply_text(about, parse_mode="Markdown")


async def run_bot():
    """Run the bot in polling mode (for development/testing)."""
    if not TELEGRAM_BOT_TOKEN:
        logger.error("TELEGRAM_BOT_TOKEN not set")
        return

    try:
        from telegram.ext import ApplicationBuilder, CommandHandler

        app = ApplicationBuilder().token(TELEGRAM_BOT_TOKEN).build()

        app.add_handler(CommandHandler("start", cmd_start))
        app.add_handler(CommandHandler("report", cmd_report))
        app.add_handler(CommandHandler("about", cmd_about))

        logger.info("🤖 Bot is running... Press Ctrl+C to stop")
        await app.run_polling()

    except ImportError:
        logger.error("python-telegram-bot not installed. Run: pip install python-telegram-bot")


# ── CLI ───────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Xmore Telegram Bot")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--send-latest", action="store_true", help="Send the latest report")
    group.add_argument("--send", type=str, help="Send a specific report file")
    group.add_argument("--run", action="store_true", help="Run bot in polling mode")

    args = parser.parse_args()

    if args.send_latest:
        asyncio.run(send_latest_report())
    elif args.send:
        path = Path(args.send)
        if not path.exists():
            logger.error(f"File not found: {path}")
            return
        report_text = path.read_text(encoding="utf-8")
        asyncio.run(send_report_to_channel(report_text))
    elif args.run:
        asyncio.run(run_bot())


if __name__ == "__main__":
    main()
