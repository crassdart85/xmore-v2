"""
Xmore KSA — X/Twitter Auto-Posting Module
Posts weekly report highlights as an Arabic thread.

Requires X API v2 credentials in .env:
    X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_SECRET

Usage:
    python x_poster.py                     # Post latest report as thread
    python x_poster.py 2026-12-18          # Post specific report
    python x_poster.py --dry-run           # Preview without posting
    python x_poster.py 2026-12-18 --dry-run
"""

import os
import sys
import re
import glob
import json
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REPORTS_DIR = os.path.join(BASE_DIR, "data", "reports")

# X API credentials
X_API_KEY = os.getenv("X_API_KEY", "")
X_API_SECRET = os.getenv("X_API_SECRET", "")
X_ACCESS_TOKEN = os.getenv("X_ACCESS_TOKEN", "")
X_ACCESS_SECRET = os.getenv("X_ACCESS_SECRET", "")

# ── Arabic month names ────────────────────────────────────────
MONTHS_AR = [
    "يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
    "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"
]


def format_date_ar(dt):
    return f"{dt.day} {MONTHS_AR[dt.month - 1]} {dt.year}"


def parse_report(report_path):
    """
    Parse a weekly report into structured sections for thread creation.
    Returns dict with title, date, market_summary, sectors, stocks, outlook.
    """
    with open(report_path, "r", encoding="utf-8") as f:
        content = f.read()

    filename = os.path.basename(report_path)
    date_str = filename.replace("weekly_", "").replace(".txt", "")
    try:
        date_obj = datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError:
        date_obj = datetime.now()

    lines = content.strip().split("\n")
    title = lines[0].strip("# ").strip()

    # Parse sections
    sections = {}
    current_section = None
    current_lines = []

    for line in lines[1:]:
        stripped = line.strip()
        if stripped.startswith("## "):
            if current_section:
                sections[current_section] = "\n".join(current_lines).strip()
            current_section = stripped[3:].strip()
            current_lines = []
        elif stripped.startswith("---"):
            continue
        elif stripped.startswith("\u0001F916") or "ليس توصية" in stripped:
            continue
        else:
            current_lines.append(stripped)

    if current_section:
        sections[current_section] = "\n".join(current_lines).strip()

    return {
        "title": title,
        "date": date_str,
        "date_ar": format_date_ar(date_obj),
        "sections": sections,
        "full_content": content,
    }


def extract_market_numbers(text):
    """Pull key numbers from the market overview text."""
    numbers = {}
    # TASI level
    tasi_match = re.search(r'(\d[\d,]+)\s*نقطة', text)
    if tasi_match:
        numbers["tasi"] = tasi_match.group(1)
    # Weekly change
    change_match = re.search(r'([\+\-]?\d+\.?\d*)\s*%', text)
    if change_match:
        numbers["change"] = change_match.group(0)
    # Volume
    vol_match = re.search(r'([\d\.]+)\s*مليار', text)
    if vol_match:
        numbers["volume"] = vol_match.group(1) + " مليار"
    return numbers


def extract_top_stocks(text):
    """Extract stock spotlights from report text."""
    stocks = []
    lines = text.split("\n")
    current_stock = None

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("### "):
            name = stripped[4:].strip()
            current_stock = {"name": name, "details": ""}
        elif current_stock and stripped:
            if not current_stock["details"]:
                current_stock["details"] = stripped
                stocks.append(current_stock)
                current_stock = None

    return stocks[:3]  # Top 3


def extract_sectors(text):
    """Extract winning/losing sectors."""
    winners = []
    losers = []
    target = None

    for line in text.split("\n"):
        stripped = line.strip()
        if "الرابحة" in stripped:
            target = winners
        elif "المتراجعة" in stripped:
            target = losers
        elif (stripped.startswith("- ") or stripped.startswith("• ")) and target is not None:
            item = stripped[2:].strip()
            # Truncate to fit tweet
            if len(item) > 60:
                item = item[:57] + "..."
            target.append(item)

    return winners[:3], losers[:2]


def build_thread(report):
    """
    Build an Arabic thread (list of tweet texts) from parsed report.
    Thread structure:
        1. Market overview headline
        2. Sector performance
        3. Stock spotlights
        4. Week ahead outlook
        5. Closing CTA
    """
    sections = report["sections"]
    tweets = []
    date_ar = report["date_ar"]

    # ── Tweet 1: Headline ─────────────────────────────────
    overview = sections.get("نظرة عامة على السوق", "")
    numbers = extract_market_numbers(overview)

    tasi = numbers.get("tasi", "—")
    change = numbers.get("change", "—")
    volume = numbers.get("volume", "—")

    tweet1 = f"""التقرير الأسبوعي للسوق السعودي
{date_ar}

تاسي: {tasi} نقطة ({change})
حجم التداول: {volume} ريال

التفاصيل في الثريد"""

    tweets.append(tweet1)

    # ── Tweet 2: Sectors ──────────────────────────────────
    sector_text = sections.get("أداء القطاعات", "")
    winners, losers = extract_sectors(sector_text)

    if winners or losers:
        lines = ["أداء القطاعات:", ""]
        if winners:
            for w in winners:
                lines.append(f"+  {w}")
        if losers:
            lines.append("")
            for l in losers:
                lines.append(f"-  {l}")

        sector_tweet = "\n".join(lines)
        # If still over 280, trim losers
        if len(sector_tweet) > 280:
            lines = ["أداء القطاعات:", ""]
            for w in winners[:2]:
                lines.append(f"+  {w}")
            for l in losers[:1]:
                lines.append(f"-  {l}")
            sector_tweet = "\n".join(lines)

        tweets.append(sector_tweet)

    # ── Tweet 3: Stock spotlights ─────────────────────────
    stocks_text = sections.get("أسهم تحت المجهر", "")
    stocks = extract_top_stocks(stocks_text)

    if stocks:
        lines = ["أسهم تحت المجهر:", ""]
        for s in stocks:
            lines.append(f"  {s['name']}")
            if s["details"]:
                # Truncate details to fit
                detail = s["details"]
                if len(detail) > 80:
                    detail = detail[:77] + "..."
                lines.append(f"  {detail}")
            lines.append("")

        tweets.append("\n".join(lines).strip())

    # ── Tweet 4: Week ahead ───────────────────────────────
    outlook = sections.get("نظرة على الأسبوع المقبل", "")
    if outlook:
        outlook_lines = [l.strip() for l in outlook.split("\n") if l.strip()]
        if outlook_lines:
            lines = ["نظرة على الأسبوع المقبل:", ""]
            for item in outlook_lines[:4]:
                if item.startswith("- ") or item.startswith("• "):
                    item = item[2:]
                lines.append(f"  {item}")

            tweets.append("\n".join(lines))

    # ── Tweet 5: Closing CTA ──────────────────────────────
    tweet_cta = """التقرير الكامل والأرشيف على:
xmore.app/ksa

تقرير تحليلي آلي من إكسمور
تحليل وليس توصية

#تاسي #السوق_السعودي #أسهم"""

    tweets.append(tweet_cta)

    return tweets


def post_thread(tweets, dry_run=False):
    """
    Post tweets as a thread to X/Twitter using API v2.
    Returns list of tweet IDs.
    """
    if dry_run:
        print("\n=== DRY RUN — Thread Preview ===\n")
        for i, tweet in enumerate(tweets, 1):
            char_count = len(tweet)
            print(f"--- Tweet {i}/{len(tweets)} ({char_count} chars) ---")
            print(tweet)
            print()
            if char_count > 280:
                print(f"  WARNING: Exceeds 280 char limit by {char_count - 280}")
        return []

    # Lazy import — only needed for actual posting
    try:
        import tweepy
    except ImportError:
        print("tweepy not installed. Run: pip install tweepy")
        print("Falling back to dry-run mode.\n")
        return post_thread(tweets, dry_run=True)

    if not all([X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_SECRET]):
        print("X API credentials not configured in .env")
        print("Required: X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_SECRET")
        print("\nFalling back to dry-run mode.\n")
        return post_thread(tweets, dry_run=True)

    # Authenticate
    client = tweepy.Client(
        consumer_key=X_API_KEY,
        consumer_secret=X_API_SECRET,
        access_token=X_ACCESS_TOKEN,
        access_token_secret=X_ACCESS_SECRET,
    )

    tweet_ids = []
    reply_to = None

    for i, tweet_text in enumerate(tweets):
        try:
            if reply_to:
                response = client.create_tweet(text=tweet_text, in_reply_to_tweet_id=reply_to)
            else:
                response = client.create_tweet(text=tweet_text)

            tweet_id = response.data["id"]
            tweet_ids.append(tweet_id)
            reply_to = tweet_id
            print(f"  Posted tweet {i + 1}/{len(tweets)}  (id: {tweet_id})")

        except Exception as e:
            print(f"  Failed tweet {i + 1}: {e}")
            break

    return tweet_ids


def post_report(date_str=None, dry_run=False):
    """
    Main entry: parse a report and post it as a thread.
    If date_str is None, posts the latest report.
    """
    if date_str:
        report_path = os.path.join(REPORTS_DIR, f"weekly_{date_str}.txt")
    else:
        report_files = sorted(glob.glob(os.path.join(REPORTS_DIR, "weekly_*.txt")))
        if not report_files:
            print("No reports found.")
            return
        report_path = report_files[-1]

    if not os.path.isfile(report_path):
        print(f"Report not found: {report_path}")
        return

    print(f"Parsing: {os.path.basename(report_path)}")
    report = parse_report(report_path)
    tweets = build_thread(report)

    print(f"Thread: {len(tweets)} tweets")
    return post_thread(tweets, dry_run=dry_run)


# ── CLI ───────────────────────────────────────────────────────
if __name__ == "__main__":
    args = sys.argv[1:]
    dry_run = "--dry-run" in args
    date_arg = next((a for a in args if a != "--dry-run"), None)

    post_report(date_str=date_arg, dry_run=dry_run)
