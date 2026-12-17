"""
Xmore Weekly Pipeline — Thursday Evening Orchestrator

Runs the full weekly Tadawul analysis pipeline:
    1. Collect Saudi news (MarketAux → Gemini sentiment)
    2. Generate Arabic weekly report (market data + technicals + news)
    3. Send report to Telegram channel
    4. Save report archive

Schedule: Every Thursday at 16:00 Riyadh time (after Tadawul closes at 15:00)
Cron:     0 16 * * 4   (in Asia/Riyadh timezone)

Usage:
    python run_weekly.py              # Run full pipeline
    python run_weekly.py --no-send    # Generate without sending to Telegram
    python run_weekly.py --dry-run    # Preview only
"""

import asyncio
import json
import logging
import sys
from datetime import datetime
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("logs/weekly_pipeline.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger(__name__)


def ensure_dirs():
    """Create required directories."""
    Path("reports").mkdir(exist_ok=True)
    Path("logs").mkdir(exist_ok=True)
    Path("data/news").mkdir(parents=True, exist_ok=True)


def run_pipeline(send_telegram: bool = True, dry_run: bool = False) -> bool:
    """
    Execute the full weekly pipeline.

    Returns True if everything succeeded.
    """
    ensure_dirs()
    start_time = datetime.now()

    logger.info("=" * 70)
    logger.info("🚀 Xmore Weekly Pipeline — Starting")
    logger.info(f"   Time: {start_time.strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info(f"   Mode: {'DRY RUN' if dry_run else 'LIVE'}")
    logger.info(f"   Telegram: {'YES' if send_telegram and not dry_run else 'NO'}")
    logger.info("=" * 70)

    # ── Step 1: Collect News ──────────────────────────────────────────────
    logger.info("\n📰 Step 1/3: Collecting Saudi news...")
    try:
        from news_saudi import collect_saudi_news
        news_data = collect_saudi_news()

        # Save news data for the report
        news_file = f"data/news/news_{start_time.strftime('%Y-%m-%d')}.json"
        Path(news_file).write_text(
            json.dumps(news_data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        logger.info(f"   📄 News saved: {news_file}")
        logger.info(f"   📊 {news_data['article_count']} articles, {len(news_data.get('sentiment', {}))} stocks analyzed")

    except Exception as e:
        logger.error(f"   ❌ News collection failed: {e}")
        logger.info("   ⚠️ Continuing without news data...")
        news_data = None

    # ── Step 2: Generate Report ───────────────────────────────────────────
    logger.info("\n📝 Step 2/3: Generating weekly report...")
    try:
        from weekly_report import generate_weekly_report
        report_text, report_path = generate_weekly_report(dry_run=dry_run)

        if not report_text:
            logger.error("   ❌ Report generation failed")
            return False

        # If we have news sentiment, append a news section to the report
        if news_data and news_data.get("sentiment"):
            news_section = _build_news_section(news_data["sentiment"])
            if news_section and report_path:
                # Insert news section before the disclaimer
                current = report_path.read_text(encoding="utf-8")
                disclaimer = "---\n🤖"
                if disclaimer in current:
                    enhanced = current.replace(
                        disclaimer,
                        f"\n{news_section}\n{disclaimer}",
                    )
                    report_path.write_text(enhanced, encoding="utf-8")
                    report_text = enhanced
                    logger.info("   ✅ News sentiment section added to report")

        logger.info(f"   ✅ Report generated ({len(report_text)} chars)")

    except Exception as e:
        logger.error(f"   ❌ Report generation failed: {e}")
        return False

    # ── Step 3: Send to Telegram ──────────────────────────────────────────
    if send_telegram and not dry_run:
        logger.info("\n📤 Step 3/3: Sending to Telegram...")
        try:
            from telegram_bot import send_report_to_channel
            success = asyncio.run(send_report_to_channel(report_text))
            if success:
                logger.info("   ✅ Telegram delivery successful")
            else:
                logger.error("   ❌ Telegram delivery failed")
        except Exception as e:
            logger.error(f"   ❌ Telegram error: {e}")
    else:
        logger.info("\n⏭️ Step 3/3: Telegram delivery skipped")

    # ── Summary ───────────────────────────────────────────────────────────
    elapsed = (datetime.now() - start_time).total_seconds()
    logger.info("\n" + "=" * 70)
    logger.info(f"✅ Pipeline complete in {elapsed:.1f}s")
    logger.info("=" * 70)

    return True


def _build_news_section(sentiment: dict) -> str:
    """Build an Arabic news sentiment section from collected data."""
    lines = ["## 📰 ملخص الأخبار والمشاعر", ""]

    # Sort by absolute sentiment score
    sorted_stocks = sorted(
        sentiment.items(),
        key=lambda x: abs(x[1].get("score", 0)),
        reverse=True,
    )

    has_news = False
    for symbol, data in sorted_stocks:
        score = data.get("score", 0)
        summary = data.get("summary_ar", "")

        if abs(score) < 0.05 or not summary or summary == "لا توجد أخبار بارزة هذا الأسبوع":
            continue

        has_news = True
        emoji = "🟢" if score > 0.2 else "🔴" if score < -0.2 else "⚪"
        stock_name = data.get("name_ar", symbol.replace(".SR", ""))

        # Try to get Arabic name from news_saudi module
        try:
            from news_saudi import STOCK_NAMES
            stock_name = STOCK_NAMES.get(symbol, {}).get("ar", stock_name)
        except ImportError:
            pass

        lines.append(f"- {emoji} **{stock_name}** ({score:+.1f}): {summary}")

    if not has_news:
        lines.append("لا توجد أخبار بارزة تؤثر على الأسهم المتابعة هذا الأسبوع.")

    return "\n".join(lines)


# ── Cron Setup Helper ─────────────────────────────────────────────────────────

def print_cron_setup():
    """Print the cron setup instructions."""
    print("""
# Xmore Weekly Pipeline — Cron Setup
# Add to crontab: crontab -e

# Run every Thursday at 16:00 Riyadh time (13:00 UTC)
0 13 * * 4 cd /home/xmore/xmore-v2 && /home/xmore/xmore-v2/venv/bin/python run_weekly.py >> /home/xmore/xmore-v2/logs/cron.log 2>&1

# Note: Tadawul closes at 15:00, this runs at 16:00 to ensure data is settled.
# Adjust the UTC offset if needed (Riyadh = UTC+3, so 16:00 Riyadh = 13:00 UTC)
""")


if __name__ == "__main__":
    dry_run = "--dry-run" in sys.argv
    no_send = "--no-send" in sys.argv
    cron_setup = "--cron-setup" in sys.argv

    if cron_setup:
        print_cron_setup()
    else:
        success = run_pipeline(
            send_telegram=not no_send,
            dry_run=dry_run,
        )
        sys.exit(0 if success else 1)
