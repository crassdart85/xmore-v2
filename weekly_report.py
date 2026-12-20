"""
Weekly Tadawul AI Analyst Report Generator

Generates a structured Arabic weekly report on the Saudi stock market,
synthesizing price data, technical indicators, and market overview
using Gemini AI.

Output: Arabic report saved as data/reports/weekly_YYYY-MM-DD.txt, the file
the KSA site (web_ksa), pdf_report.py and x_poster.py read.

Usage:
    python weekly_report.py              # Generate this week's report
    python weekly_report.py --dry-run    # Preview without saving
"""

import json
import logging
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import yfinance as yf

# Repo root = folder of this file, so paths don't depend on the cwd (cron).
REPO_ROOT = Path(__file__).resolve().parent

try:
    from dotenv import load_dotenv
    load_dotenv(REPO_ROOT / ".env")
except ImportError:
    pass

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

# ── Config ────────────────────────────────────────────────────────────────────

GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

# Use whichever key is available
API_KEY = GEMINI_API_KEY or GOOGLE_API_KEY

# Top Tadawul stocks to analyze (curated for weekly report)
REPORT_WATCHLIST = [
    {"symbol": "2222.SR", "name_ar": "أرامكو السعودية", "name_en": "Saudi Aramco", "sector": "الطاقة"},
    {"symbol": "1120.SR", "name_ar": "مصرف الراجحي", "name_en": "Al Rajhi Bank", "sector": "البنوك"},
    {"symbol": "1180.SR", "name_ar": "البنك الأهلي السعودي", "name_en": "SNB", "sector": "البنوك"},
    {"symbol": "7010.SR", "name_ar": "الاتصالات السعودية", "name_en": "STC", "sector": "الاتصالات"},
    {"symbol": "2010.SR", "name_ar": "سابك", "name_en": "SABIC", "sector": "البتروكيماويات"},
    {"symbol": "2082.SR", "name_ar": "أكوا باور", "name_en": "ACWA Power", "sector": "المرافق"},
    {"symbol": "1150.SR", "name_ar": "بنك الإنماء", "name_en": "Alinma Bank", "sector": "البنوك"},
    {"symbol": "4190.SR", "name_ar": "جرير", "name_en": "Jarir", "sector": "التجزئة"},
    {"symbol": "2280.SR", "name_ar": "المراعي", "name_en": "Almarai", "sector": "الغذاء"},
    {"symbol": "4013.SR", "name_ar": "د. سليمان الحبيب", "name_en": "Dr. Sulaiman Al Habib", "sector": "الرعاية الصحية"},
    {"symbol": "7203.SR", "name_ar": "علم", "name_en": "Elm", "sector": "التقنية"},
    {"symbol": "1010.SR", "name_ar": "بنك الرياض", "name_en": "Riyad Bank", "sector": "البنوك"},
]

# TASI index
TASI_SYMBOL = "^TASI.SR"

# Same folder and naming the KSA site reads: data/reports/weekly_YYYY-MM-DD.txt
REPORTS_DIR = REPO_ROOT / "data" / "reports"


# ── Data Collection ───────────────────────────────────────────────────────────

def fetch_stock_data(symbol: str, period: str = "1mo") -> dict | None:
    """Fetch OHLCV + info for a single stock."""
    try:
        ticker = yf.Ticker(symbol)
        hist = ticker.history(period=period)
        if hist.empty:
            logger.warning(f"No data for {symbol}")
            return None

        info = ticker.info
        close = hist["Close"]

        # Technical indicators
        delta = close.diff()
        gain = delta.where(delta > 0, 0).rolling(14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
        rs = gain / loss
        rsi = 100 - (100 / (1 + rs))

        ma10 = close.rolling(10).mean()
        ma20 = close.rolling(20).mean()

        # Weekly performance: use last 5 trading days if available
        week_days = min(5, len(close) - 1) if len(close) > 1 else 0
        if week_days > 0:
            week_close = close.iloc[-1]
            week_open = close.iloc[-(week_days + 1)]
            week_change_pct = ((week_close - week_open) / week_open) * 100
        else:
            week_change_pct = 0.0

        # Volume trend
        vol = hist["Volume"]
        avg_vol_20 = vol.rolling(20).mean().iloc[-1] if len(vol) >= 20 else vol.mean()
        latest_vol = vol.iloc[-1]
        vol_ratio = latest_vol / avg_vol_20 if avg_vol_20 > 0 else 1.0

        return {
            "symbol": symbol,
            "latest_close": float(close.iloc[-1]),
            "week_change_pct": float(week_change_pct),
            "rsi_14": float(rsi.iloc[-1]) if not np.isnan(rsi.iloc[-1]) else None,
            "ma10": float(ma10.iloc[-1]) if not np.isnan(ma10.iloc[-1]) else None,
            "ma20": float(ma20.iloc[-1]) if not np.isnan(ma20.iloc[-1]) else None,
            "above_ma10": bool(close.iloc[-1] > ma10.iloc[-1]) if not np.isnan(ma10.iloc[-1]) else None,
            "above_ma20": bool(close.iloc[-1] > ma20.iloc[-1]) if not np.isnan(ma20.iloc[-1]) else None,
            "latest_volume": int(latest_vol),
            "avg_volume_20d": int(avg_vol_20) if not np.isnan(avg_vol_20) else 0,
            "volume_ratio": float(vol_ratio),
            "high_52w": info.get("fiftyTwoWeekHigh"),
            "low_52w": info.get("fiftyTwoWeekLow"),
            "pe_ratio": info.get("trailingPE"),
            "market_cap": info.get("marketCap"),
            "sector": info.get("sector", ""),
        }
    except Exception as e:
        logger.error(f"Error fetching {symbol}: {e}")
        return None


def fetch_tasi_data() -> dict | None:
    """Fetch TASI index performance."""
    try:
        ticker = yf.Ticker(TASI_SYMBOL)
        hist = ticker.history(period="1mo")
        if hist.empty:
            return None

        close = hist["Close"]
        # Weekly change: use last 5 trading days if available, otherwise what we have
        week_days = min(5, len(close) - 1) if len(close) > 1 else 0
        if week_days > 0:
            week_change = ((close.iloc[-1] - close.iloc[-(week_days + 1)]) / close.iloc[-(week_days + 1)]) * 100
        else:
            week_change = 0.0

        if len(close) > 1:
            month_change = ((close.iloc[-1] - close.iloc[0]) / close.iloc[0]) * 100
        else:
            month_change = 0.0

        return {
            "latest": float(close.iloc[-1]),
            "week_change_pct": float(week_change),
            "month_change_pct": float(month_change),
            "week_high": float(close.iloc[-5:].max()),
            "week_low": float(close.iloc[-5:].min()),
        }
    except Exception as e:
        logger.error(f"Error fetching TASI: {e}")
        return None


def collect_all_data() -> dict:
    """Collect all data needed for the weekly report."""
    logger.info("📊 Collecting Tadawul data...")

    tasi = fetch_tasi_data()
    logger.info(f"  TASI: {tasi['latest']:.2f} ({tasi['week_change_pct']:+.2f}%)" if tasi else "  TASI: NO DATA")

    stocks = []
    for stock_info in REPORT_WATCHLIST:
        data = fetch_stock_data(stock_info["symbol"])
        if data:
            data["name_ar"] = stock_info["name_ar"]
            data["name_en"] = stock_info["name_en"]
            data["sector_ar"] = stock_info["sector"]
            stocks.append(data)
            logger.info(f"  {stock_info['name_en']:25s} | {data['latest_close']:>8.2f} SAR | Week: {data['week_change_pct']:+.2f}%")

    # Sort by absolute weekly change to find movers
    stocks.sort(key=lambda x: abs(x["week_change_pct"]), reverse=True)

    # Sector performance
    sectors = {}
    for s in stocks:
        sec = s["sector_ar"]
        if sec not in sectors:
            sectors[sec] = []
        sectors[sec].append(s["week_change_pct"])

    sector_perf = {
        sec: sum(changes) / len(changes)
        for sec, changes in sectors.items()
    }

    return {
        "tasi": tasi,
        "stocks": stocks,
        "sector_performance": sector_perf,
        "report_date": datetime.now().strftime("%Y-%m-%d"),
        "top_gainers": [s for s in stocks if s["week_change_pct"] > 0][:3],
        "top_losers": [s for s in stocks if s["week_change_pct"] < 0][:3],
    }


# ── Report Generation ─────────────────────────────────────────────────────────

def build_gemini_prompt(data: dict) -> str:
    """Build the Gemini prompt for Arabic report generation."""

    tasi = data["tasi"]
    stocks_summary = []
    for s in data["stocks"]:
        entry = {
            "الرمز": s["symbol"].replace(".SR", ""),
            "الاسم": s["name_ar"],
            "القطاع": s["sector_ar"],
            "السعر": f"{s['latest_close']:.2f} ريال",
            "التغير_الأسبوعي": f"{s['week_change_pct']:+.2f}%",
            "RSI": f"{s['rsi_14']:.1f}" if s.get("rsi_14") else "غير متاح",
            "فوق_MA10": "نعم" if s.get("above_ma10") else "لا",
            "فوق_MA20": "نعم" if s.get("above_ma20") else "لا",
            "نسبة_الحجم": f"{s['volume_ratio']:.2f}x" if s.get("volume_ratio") else "غير متاح",
            "مكرر_الربحية": f"{s['pe_ratio']:.1f}" if s.get("pe_ratio") else "غير متاح",
        }
        stocks_summary.append(entry)

    sector_summary = {k: f"{v:+.2f}%" for k, v in data["sector_performance"].items()}

    prompt = f"""أنت محلل مالي متخصص في السوق السعودي (تداول). مهمتك كتابة تقرير أسبوعي تحليلي باللغة العربية.

## البيانات المتاحة

### أداء مؤشر تاسي هذا الأسبوع:
- الإغلاق: {tasi['latest']:,.2f} نقطة
- التغير الأسبوعي: {tasi['week_change_pct']:+.2f}%
- التغير الشهري: {tasi['month_change_pct']:+.2f}%
- أعلى سعر أسبوعي: {tasi['week_high']:,.2f}
- أدنى سعر أسبوعي: {tasi['week_low']:,.2f}

### أداء القطاعات:
{json.dumps(sector_summary, ensure_ascii=False, indent=2)}

### بيانات الأسهم:
{json.dumps(stocks_summary, ensure_ascii=False, indent=2)}

## المطلوب

اكتب تقرير أسبوعي بالتنسيق التالي بالضبط (Markdown):

```
📊 تقرير إكسمور الأسبوعي — السوق السعودي
{data['report_date']}

## 🏛️ نظرة عامة على السوق

[فقرة واحدة تلخص أداء تاسي هذا الأسبوع مع السياق — هل هو استمرار لاتجاه؟ تعافي؟ تراجع؟ اذكر الأرقام]

## 📈 أداء القطاعات

[جدول أو قائمة مختصرة بأداء كل قطاع مع تعليق سطر واحد على القطاع الأفضل والأسوأ]

## 🔍 أسهم تحت المجهر

[اختر 3-4 أسهم من البيانات الأكثر إثارة للاهتمام (أكبر تحرك، RSI متطرف، حجم غير عادي) واكتب لكل سهم:]
- ماذا حدث هذا الأسبوع (سعر، تغير)
- القراءة الفنية (RSI، المتوسطات المتحركة)
- ما يستحق المراقبة الأسبوع القادم

## 📉 مستويات مهمة

[اذكر مستويات الدعم والمقاومة الرئيسية لتاسي والأسهم الأكثر تداولاً]

## 👁️ ما يجب مراقبته الأسبوع القادم

[3-4 نقاط عن أحداث أو مستويات مهمة للأسبوع القادم]

---
🤖 تقرير تحليلي آلي من منصة إكسمور — ليس توصية استثمارية
📊 البيانات من: Yahoo Finance | التحليل: Gemini AI
```

## تعليمات مهمة:
1. اكتب بالعربية الفصحى المبسطة — واضح ومباشر، بدون تعقيد أكاديمي
2. استخدم الأرقام الفعلية من البيانات — لا تخترع أرقاماً
3. كن محايداً — لا تعطِ توصيات شراء أو بيع صريحة
4. إذا RSI فوق 70 قل "في منطقة تشبع شراء"، إذا تحت 30 قل "في منطقة تشبع بيع"
5. التقرير يجب أن يكون 400-600 كلمة — مختصر وقيّم
6. لا تضف مقدمة أو خاتمة خارج التنسيق المطلوب
"""
    return prompt


def generate_report_with_gemini(data: dict) -> str | None:
    """Call Gemini to generate the Arabic weekly report."""
    if not API_KEY:
        logger.error("No Gemini/Google API key set. Set GEMINI_API_KEY or GOOGLE_API_KEY.")
        return None

    try:
        from google import genai
        from google.genai import types as genai_types

        client = genai.Client(api_key=API_KEY)
        prompt = build_gemini_prompt(data)

        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=genai_types.GenerateContentConfig(
                temperature=0.3,  # Low for factual, consistent output
                max_output_tokens=4096,
            ),
        )

        report_text = response.text
        logger.info(f"✅ Gemini report generated ({len(report_text)} chars)")
        return report_text

    except Exception as e:
        logger.error(f"Gemini API error: {e}")
        return None


def generate_fallback_report(data: dict) -> str:
    """Generate a basic report without Gemini (template-based fallback)."""
    tasi = data["tasi"]
    report_date = data["report_date"]

    # Determine TASI trend
    if tasi["week_change_pct"] > 0.5:
        tasi_trend = "ارتفاعاً ملحوظاً"
    elif tasi["week_change_pct"] > 0:
        tasi_trend = "ارتفاعاً طفيفاً"
    elif tasi["week_change_pct"] > -0.5:
        tasi_trend = "تراجعاً طفيفاً"
    else:
        tasi_trend = "تراجعاً ملحوظاً"

    # Build stocks section
    spotlight_stocks = data["stocks"][:4]
    stocks_section = ""
    for s in spotlight_stocks:
        rsi_comment = ""
        if s.get("rsi_14"):
            if s["rsi_14"] > 70:
                rsi_comment = "في منطقة تشبع شراء"
            elif s["rsi_14"] < 30:
                rsi_comment = "في منطقة تشبع بيع"
            else:
                rsi_comment = f"عند {s['rsi_14']:.0f}"

        ma_comment = ""
        if s.get("above_ma10") is not None:
            if s["above_ma10"] and s.get("above_ma20"):
                ma_comment = "فوق المتوسطات المتحركة"
            elif not s["above_ma10"] and not s.get("above_ma20"):
                ma_comment = "تحت المتوسطات المتحركة"
            else:
                ma_comment = "بين المتوسطات المتحركة"

        stocks_section += f"""
### {s['name_ar']} ({s['symbol'].replace('.SR', '')})
- السعر: {s['latest_close']:.2f} ريال ({s['week_change_pct']:+.2f}% هذا الأسبوع)
- RSI: {rsi_comment}
- المتوسطات: {ma_comment}
- الحجم: {s['volume_ratio']:.1f}x من المتوسط
"""

    # Build sector section
    sector_lines = []
    sorted_sectors = sorted(data["sector_performance"].items(), key=lambda x: x[1], reverse=True)
    for sec, change in sorted_sectors:
        emoji = "🟢" if change > 0 else "🔴" if change < 0 else "⚪"
        sector_lines.append(f"- {emoji} {sec}: {change:+.2f}%")

    sectors_text = "\n".join(sector_lines)

    # Gainers / Losers
    gainers = data.get("top_gainers", [])
    losers = data.get("top_losers", [])

    gainers_text = ", ".join(f"{g['name_ar']} ({g['week_change_pct']:+.2f}%)" for g in gainers) or "لا يوجد"
    losers_text = ", ".join(f"{l['name_ar']} ({l['week_change_pct']:+.2f}%)" for l in losers) or "لا يوجد"

    report = f"""📊 تقرير إكسمور الأسبوعي — السوق السعودي
{report_date}

## 🏛️ نظرة عامة على السوق

أغلق مؤشر تاسي عند {tasi['latest']:,.2f} نقطة، مسجلاً {tasi_trend} بنسبة {tasi['week_change_pct']:+.2f}% خلال الأسبوع. على المستوى الشهري، يتحرك المؤشر بنسبة {tasi['month_change_pct']:+.2f}%. تراوح المؤشر خلال الأسبوع بين {tasi['week_low']:,.2f} و {tasi['week_high']:,.2f} نقطة.

الأفضل أداءً: {gainers_text}
الأسوأ أداءً: {losers_text}

## 📈 أداء القطاعات

{sectors_text}

## 🔍 أسهم تحت المجهر
{stocks_section}

## 👁️ ما يجب مراقبته الأسبوع القادم

- مستوى تاسي {tasi['latest']:,.0f} كمستوى دعم/مقاومة رئيسي
- أحجام التداول — هل تعود للمعدلات الطبيعية؟
- أي إعلانات أرباح أو توزيعات متوقعة

---
🤖 تقرير تحليلي آلي من منصة إكسمور — ليس توصية استثمارية
📊 البيانات من: Yahoo Finance
"""
    return report


# ── Save & Publish ────────────────────────────────────────────────────────────

MONTHS_AR = [
    "يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
    "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر",
]


def normalize_report(report: str, report_date: str) -> str:
    """
    Shape the report the way the KSA site renders it:
    - drop ``` fences Gemini sometimes wraps the whole answer in
    - drop **bold** markers (the site shows them as literal asterisks)
    - first line becomes "# التقرير الأسبوعي للسوق السعودي — <date>" (site/PDF title)
    """
    lines = [ln for ln in report.strip().split("\n") if not ln.strip().startswith("```")]
    lines = [ln.replace("**", "") for ln in lines]
    while lines and not lines[0].strip():
        lines.pop(0)

    # Drop the model's own title line and the bare date line under it
    if lines and not lines[0].lstrip().startswith("##"):
        lines.pop(0)
    while lines and lines[0].strip() in ("", report_date):
        lines.pop(0)

    try:
        dt = datetime.strptime(report_date, "%Y-%m-%d")
        date_label = f"{dt.day} {MONTHS_AR[dt.month - 1]} {dt.year}"
    except ValueError:
        date_label = report_date

    header = f"# التقرير الأسبوعي للسوق السعودي — {date_label}"
    return header + "\n\n" + "\n".join(lines).rstrip() + "\n"


def save_report(report: str, report_date: str) -> Path:
    """Save the report where the KSA site reads it (weekly_YYYY-MM-DD.txt)."""
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    filepath = REPORTS_DIR / f"weekly_{report_date}.txt"
    filepath.write_text(report, encoding="utf-8")
    logger.info(f"📄 Report saved: {filepath}")
    return filepath


# ── Main ──────────────────────────────────────────────────────────────────────

def generate_weekly_report(dry_run: bool = False) -> tuple[str, Path | None]:
    """
    Main entry point: collect data, generate report, save it.

    Returns:
        (report_text, file_path) — file_path is None if dry_run
    """
    logger.info("=" * 60)
    logger.info("🚀 Starting Xmore Weekly Report Generation")
    logger.info("=" * 60)

    # 1. Collect data
    data = collect_all_data()

    if not data["tasi"]:
        logger.error("❌ Could not fetch TASI data. Aborting.")
        return ("", None)

    if len(data["stocks"]) < 3:
        logger.warning(f"⚠️ Only {len(data['stocks'])} stocks collected. Report may be thin.")

    # 2. Generate report
    logger.info("\n📝 Generating Arabic report...")
    report = generate_report_with_gemini(data)

    if not report:
        logger.warning("⚠️ Gemini unavailable, using template fallback")
        report = generate_fallback_report(data)

    report = normalize_report(report, data["report_date"])

    # 3. Save
    if dry_run:
        logger.info("\n--- DRY RUN — Report Preview ---")
        print(report)
        return (report, None)
    else:
        filepath = save_report(report, data["report_date"])
        return (report, filepath)


if __name__ == "__main__":
    dry_run = "--dry-run" in sys.argv
    report_text, filepath = generate_weekly_report(dry_run=dry_run)

    if filepath:
        print(f"\n✅ Report ready: {filepath}")
    elif report_text:
        print("\n✅ Dry run complete")
    else:
        print("\n❌ Report generation failed")
        sys.exit(1)
