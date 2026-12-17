"""
Saudi Arabic News Pipeline

Collects Saudi market news from MarketAux and processes Arabic sentiment
using Gemini 2.5 Flash. Feeds into the weekly report generator.

News sources (priority order):
    1. MarketAux — 248 Saudi financial entities, English headlines
    2. Gemini search grounding — Arabic news via Google Search integration

Sentiment analysis:
    - Gemini 2.5 Flash with Arabic prompt
    - Returns sentiment score (-1.0 to +1.0) per stock
    - Summarizes key news in Arabic for the weekly report

Usage:
    python news_saudi.py              # Collect news for all watchlist stocks
    python news_saudi.py --symbol 2222.SR   # Single stock
"""

import json
import logging
import os
import sys
from datetime import datetime, timedelta

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

MARKETAUX_API_KEY = os.getenv("MARKETAUX_API_KEY", "")
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")

API_KEY = GEMINI_API_KEY or GOOGLE_API_KEY

# MarketAux Tadawul entity mapping (symbol -> MarketAux entity ID patterns)
# MarketAux uses exchange:ticker format for Saudi stocks
TADAWUL_MARKETAUX = {
    "2222.SR": "tadawul:2222",
    "1120.SR": "tadawul:1120",
    "1180.SR": "tadawul:1180",
    "7010.SR": "tadawul:7010",
    "2010.SR": "tadawul:2010",
    "2082.SR": "tadawul:2082",
    "1150.SR": "tadawul:1150",
    "4190.SR": "tadawul:4190",
    "2280.SR": "tadawul:2280",
    "4013.SR": "tadawul:4013",
    "7203.SR": "tadawul:7203",
    "1010.SR": "tadawul:1010",
}

STOCK_NAMES = {
    "2222.SR": {"ar": "أرامكو السعودية", "en": "Saudi Aramco"},
    "1120.SR": {"ar": "مصرف الراجحي", "en": "Al Rajhi Bank"},
    "1180.SR": {"ar": "البنك الأهلي السعودي", "en": "SNB"},
    "7010.SR": {"ar": "الاتصالات السعودية", "en": "STC"},
    "2010.SR": {"ar": "سابك", "en": "SABIC"},
    "2082.SR": {"ar": "أكوا باور", "en": "ACWA Power"},
    "1150.SR": {"ar": "بنك الإنماء", "en": "Alinma Bank"},
    "4190.SR": {"ar": "جرير", "en": "Jarir"},
    "2280.SR": {"ar": "المراعي", "en": "Almarai"},
    "4013.SR": {"ar": "د. سليمان الحبيب", "en": "Dr. Sulaiman Al Habib"},
    "7203.SR": {"ar": "علم", "en": "Elm"},
    "1010.SR": {"ar": "بنك الرياض", "en": "Riyad Bank"},
}


# ── MarketAux News Collection ────────────────────────────────────────────────

def fetch_marketaux_news(symbols: list[str] | None = None, days_back: int = 7) -> list[dict]:
    """
    Fetch Saudi market news from MarketAux API.

    Args:
        symbols: List of .SR symbols to filter by, or None for general Saudi news
        days_back: How many days back to search

    Returns:
        List of news articles with title, description, source, date
    """
    if not MARKETAUX_API_KEY:
        logger.warning("MARKETAUX_API_KEY not set, skipping MarketAux")
        return []

    import requests

    published_after = (datetime.now() - timedelta(days=days_back)).strftime("%Y-%m-%dT00:00")

    all_articles = []

    # General Saudi market search
    params = {
        "api_token": MARKETAUX_API_KEY,
        "countries": "sa",
        "published_after": published_after,
        "language": "en,ar",
        "limit": 50,
        "sort": "published_on",
        "sort_order": "desc",
    }

    # If specific symbols provided, also search by entity
    if symbols:
        entity_ids = [TADAWUL_MARKETAUX.get(s, "") for s in symbols if s in TADAWUL_MARKETAUX]
        entity_ids = [e for e in entity_ids if e]
        if entity_ids:
            params["entities"] = ",".join(entity_ids[:5])  # API limit

    try:
        resp = requests.get(
            "https://api.marketaux.com/v1/news/all",
            params=params,
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()

        for article in data.get("data", []):
            all_articles.append({
                "title": article.get("title", ""),
                "description": article.get("description", ""),
                "source": article.get("source", ""),
                "url": article.get("url", ""),
                "published_at": article.get("published_at", ""),
                "language": article.get("language", "en"),
                "entities": [
                    e.get("symbol", "") for e in article.get("entities", [])
                ],
                "relevance_score": max(
                    (e.get("match_score", 0) for e in article.get("entities", [])),
                    default=0,
                ),
            })

        logger.info(f"📰 MarketAux: {len(all_articles)} articles fetched")

    except Exception as e:
        logger.error(f"MarketAux API error: {e}")

    return all_articles


# ── Gemini Sentiment Analysis ─────────────────────────────────────────────────

def analyze_sentiment_batch(articles: list[dict], stocks: list[str]) -> dict:
    """
    Use Gemini to analyze sentiment from collected news articles.

    Returns:
        Dict mapping symbol -> {
            "score": float (-1.0 to +1.0),
            "summary_ar": str (Arabic summary of key news),
            "key_events": list[str] (notable events in Arabic)
        }
    """
    if not API_KEY:
        logger.warning("No Gemini API key, returning empty sentiment")
        return {}

    if not articles:
        logger.info("No articles to analyze")
        return {}

    try:
        from google import genai
        from google.genai import types as genai_types

        client = genai.Client(api_key=API_KEY)

        # Build the news digest for Gemini
        news_text = ""
        for i, article in enumerate(articles[:30]):  # Cap at 30 articles
            news_text += f"\n[{i+1}] {article['title']}\n"
            if article.get("description"):
                news_text += f"    {article['description'][:200]}\n"
            news_text += f"    المصدر: {article['source']} | التاريخ: {article['published_at']}\n"

        # Build company list
        company_list = json.dumps(
            [{"symbol": s, "name_ar": STOCK_NAMES.get(s, {}).get("ar", s)} for s in stocks],
            ensure_ascii=False,
        )

        prompt = f"""أنت محلل أخبار مالية متخصص في السوق السعودي (تداول).

## الأخبار المتاحة:
{news_text}

## الأسهم المطلوب تحليلها:
{company_list}

## المطلوب:
حلل الأخبار وأعطني لكل سهم:
1. درجة المشاعر (sentiment score) من -1.0 (سلبي جداً) إلى +1.0 (إيجابي جداً)، 0.0 إذا لا توجد أخبار
2. ملخص بالعربية (جملة أو جملتين) عن أهم خبر يخص السهم
3. الأحداث الرئيسية (قائمة مختصرة)

أجب بتنسيق JSON فقط:
{{
    "2222.SR": {{
        "score": 0.3,
        "summary_ar": "أعلنت أرامكو عن...",
        "key_events": ["إعلان أرباح", "توزيعات"]
    }},
    ...
}}

إذا لم تجد أخبار عن سهم معين، اكتب score: 0.0 و summary_ar: "لا توجد أخبار بارزة هذا الأسبوع"

أجب بـ JSON فقط، بدون أي نص إضافي.
"""

        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=genai_types.GenerateContentConfig(
                temperature=0.1,
                max_output_tokens=4096,
                response_mime_type="application/json",
            ),
        )

        # Parse JSON response
        result_text = response.text.strip()
        # Remove markdown code fences if present
        if result_text.startswith("```"):
            result_text = result_text.split("\n", 1)[1]
            if result_text.endswith("```"):
                result_text = result_text[:-3]

        sentiment_data = json.loads(result_text)
        logger.info(f"✅ Sentiment analyzed for {len(sentiment_data)} stocks")
        return sentiment_data

    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse Gemini sentiment JSON: {e}")
        return {}
    except Exception as e:
        logger.error(f"Gemini sentiment error: {e}")
        return {}


# ── Combined Pipeline ─────────────────────────────────────────────────────────

def collect_saudi_news(symbols: list[str] | None = None) -> dict:
    """
    Main entry point: collect news and analyze sentiment for Saudi stocks.

    Args:
        symbols: List of .SR symbols, or None for the full watchlist

    Returns:
        {
            "articles": list of raw articles,
            "sentiment": dict mapping symbol -> sentiment data,
            "collected_at": ISO timestamp
        }
    """
    if symbols is None:
        symbols = list(STOCK_NAMES.keys())

    logger.info(f"📰 Collecting Saudi news for {len(symbols)} stocks...")

    # 1. Collect from MarketAux
    articles = fetch_marketaux_news(symbols)

    # 2. Analyze sentiment with Gemini
    sentiment = analyze_sentiment_batch(articles, symbols)

    result = {
        "articles": articles,
        "sentiment": sentiment,
        "collected_at": datetime.now().isoformat(),
        "stock_count": len(symbols),
        "article_count": len(articles),
    }

    # Log summary
    for symbol in symbols:
        s = sentiment.get(symbol, {})
        score = s.get("score", 0)
        summary = s.get("summary_ar", "—")[:50]
        emoji = "🟢" if score > 0.2 else "🔴" if score < -0.2 else "⚪"
        logger.info(f"  {emoji} {STOCK_NAMES.get(symbol, {}).get('en', symbol):25s} | Score: {score:+.2f} | {summary}")

    return result


# ── CLI ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Saudi News Pipeline")
    parser.add_argument("--symbol", type=str, help="Single symbol to analyze (e.g., 2222.SR)")
    parser.add_argument("--save", type=str, help="Save results to JSON file")
    args = parser.parse_args()

    symbols = [args.symbol] if args.symbol else None
    result = collect_saudi_news(symbols)

    print(f"\n📊 Collected {result['article_count']} articles, analyzed {result['stock_count']} stocks")

    if args.save:
        from pathlib import Path
        Path(args.save).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"💾 Saved to {args.save}")
