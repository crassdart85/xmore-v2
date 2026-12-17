"""
Xmore KSA — Tadawul Weekly AI Analyst
Landing page + report archive
"""
import os
import sys
import json
import glob
from datetime import datetime
from flask import Flask, render_template, abort, url_for, send_file, jsonify, request

# Add parent dir so we can import sibling modules
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from pdf_report import generate_pdf

app = Flask(__name__)

# Reports directory — relative to repo root
REPORTS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "reports")
NEWS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "news")


def get_reports():
    """Load all saved reports, newest first."""
    reports = []
    if not os.path.isdir(REPORTS_DIR):
        return reports

    for filepath in glob.glob(os.path.join(REPORTS_DIR, "weekly_*.txt")):
        filename = os.path.basename(filepath)
        # Extract date from filename: weekly_YYYY-MM-DD.txt
        try:
            date_str = filename.replace("weekly_", "").replace(".txt", "")
            date_obj = datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            continue

        with open(filepath, "r", encoding="utf-8") as f:
            content = f.read()

        # Extract first line as title, rest as body
        lines = content.strip().split("\n")
        title = lines[0].strip("# ").strip() if lines else f"تقرير {date_str}"
        # Get a preview (first ~200 chars of body)
        body = "\n".join(lines[1:]).strip()
        preview = body[:200] + "..." if len(body) > 200 else body

        reports.append({
            "date": date_str,
            "date_obj": date_obj,
            "date_ar": format_date_ar(date_obj),
            "title": title,
            "preview": preview,
            "content": content,
            "filename": filename,
        })

    reports.sort(key=lambda r: r["date_obj"], reverse=True)
    return reports


def format_date_ar(dt):
    """Format date in Arabic style."""
    months_ar = [
        "يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
        "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"
    ]
    return f"{dt.day} {months_ar[dt.month - 1]} {dt.year}"


def format_report_html(content):
    """Convert report text to HTML with proper formatting."""
    lines = content.strip().split("\n")
    html_parts = []

    for line in lines:
        line = line.strip()
        if not line:
            html_parts.append("<br>")
        elif line.startswith("# "):
            html_parts.append(f'<h1>{line[2:]}</h1>')
        elif line.startswith("## "):
            html_parts.append(f'<h2>{line[3:]}</h2>')
        elif line.startswith("### "):
            html_parts.append(f'<h3>{line[4:]}</h3>')
        elif line.startswith("---"):
            html_parts.append("<hr>")
        elif line.startswith("- ") or line.startswith("• "):
            html_parts.append(f'<li>{line[2:]}</li>')
        elif line.startswith("🤖") or line.startswith("⚠"):
            html_parts.append(f'<p class="disclaimer">{line}</p>')
        else:
            html_parts.append(f"<p>{line}</p>")

    return "\n".join(html_parts)


@app.context_processor
def inject_now():
    return {"now": datetime.now()}


@app.route("/")
def index():
    """Landing page with latest report."""
    reports = get_reports()
    latest = reports[0] if reports else None
    return render_template("index.html", latest=latest, report_count=len(reports))


@app.route("/report/<date_str>")
def report(date_str):
    """View a specific weekly report."""
    reports = get_reports()
    report = next((r for r in reports if r["date"] == date_str), None)
    if not report:
        abort(404)

    report_html = format_report_html(report["content"])
    return render_template("report.html", report=report, report_html=report_html)


@app.route("/archive")
def archive():
    """List all past reports."""
    reports = get_reports()
    return render_template("archive.html", reports=reports)


@app.route("/report/<date_str>/pdf")
def report_pdf(date_str):
    """Download branded PDF of a weekly report."""
    txt_path = os.path.join(REPORTS_DIR, f"weekly_{date_str}.txt")
    if not os.path.isfile(txt_path):
        abort(404)

    pdf_dir = os.path.join(os.path.dirname(REPORTS_DIR), "pdfs")
    pdf_path = os.path.join(pdf_dir, f"xmore_weekly_{date_str}.pdf")

    # Generate if not cached
    if not os.path.isfile(pdf_path):
        generate_pdf(txt_path, pdf_path)

    return send_file(
        pdf_path,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"xmore_weekly_{date_str}.pdf",
    )


# ── Stock detail pages ────────────────────────────────────────

STOCK_WATCHLIST = {
    "2222": {"name_ar": "أرامكو السعودية", "name_en": "Saudi Aramco", "sector": "الطاقة"},
    "1120": {"name_ar": "مصرف الراجحي", "name_en": "Al Rajhi Bank", "sector": "البنوك"},
    "1180": {"name_ar": "مصرف الإنماء", "name_en": "Alinma Bank", "sector": "البنوك"},
    "7010": {"name_ar": "الاتصالات السعودية", "name_en": "stc", "sector": "الاتصالات"},
    "2010": {"name_ar": "سابك", "name_en": "SABIC", "sector": "المواد الأساسية"},
    "2082": {"name_ar": "أكوا باور", "name_en": "ACWA Power", "sector": "المرافق العامة"},
    "1150": {"name_ar": "بنك الجزيرة", "name_en": "Bank AlJazira", "sector": "البنوك"},
    "4190": {"name_ar": "جرير", "name_en": "Jarir", "sector": "التجزئة"},
    "2280": {"name_ar": "المراعي", "name_en": "Almarai", "sector": "الأغذية"},
    "4013": {"name_ar": "سلوشنز", "name_en": "solutions", "sector": "التقنية"},
    "7203": {"name_ar": "المتكاملة", "name_en": "Integrated Telecom", "sector": "الاتصالات"},
    "1010": {"name_ar": "الرياض", "name_en": "Riyad Bank", "sector": "البنوك"},
}


def get_stock_mentions(ticker):
    """Find this ticker's mentions across all weekly reports."""
    mentions = []
    if not os.path.isdir(REPORTS_DIR):
        return mentions

    for filepath in sorted(glob.glob(os.path.join(REPORTS_DIR, "weekly_*.txt")), reverse=True):
        with open(filepath, "r", encoding="utf-8") as f:
            content = f.read()

        if ticker in content:
            filename = os.path.basename(filepath)
            date_str = filename.replace("weekly_", "").replace(".txt", "")
            try:
                date_obj = datetime.strptime(date_str, "%Y-%m-%d")
            except ValueError:
                continue

            # Extract the paragraph mentioning this ticker
            lines = content.split("\n")
            snippet_lines = []
            capturing = False
            for line in lines:
                if ticker in line:
                    capturing = True
                    snippet_lines.append(line.strip())
                elif capturing:
                    stripped = line.strip()
                    if stripped.startswith("#") or stripped.startswith("---") or not stripped:
                        break
                    snippet_lines.append(stripped)

            mentions.append({
                "date": date_str,
                "date_ar": format_date_ar(date_obj),
                "snippet": " ".join(snippet_lines),
            })

    return mentions[:10]  # Last 10 mentions


@app.route("/stock/<ticker>")
def stock_detail(ticker):
    """Individual stock page."""
    stock = STOCK_WATCHLIST.get(ticker)
    if not stock:
        abort(404)

    mentions = get_stock_mentions(ticker)

    return render_template(
        "stock.html",
        ticker=ticker,
        stock=stock,
        mentions=mentions,
        all_stocks=STOCK_WATCHLIST,
    )


@app.route("/stocks")
def stocks_list():
    """All tracked stocks."""
    return render_template("stocks.html", stocks=STOCK_WATCHLIST)


# ── REST API ──────────────────────────────────────────────────

@app.route("/api/v1/reports")
def api_reports():
    """List all reports with metadata."""
    reports = get_reports()
    return jsonify({
        "count": len(reports),
        "reports": [
            {
                "date": r["date"],
                "date_ar": r["date_ar"],
                "title": r["title"],
                "preview": r["preview"],
                "url": url_for("report", date_str=r["date"], _external=True),
                "pdf_url": url_for("report_pdf", date_str=r["date"], _external=True),
            }
            for r in reports
        ],
    })


@app.route("/api/v1/reports/<date_str>")
def api_report_detail(date_str):
    """Full report content."""
    reports = get_reports()
    report = next((r for r in reports if r["date"] == date_str), None)
    if not report:
        return jsonify({"error": "Report not found"}), 404

    return jsonify({
        "date": report["date"],
        "date_ar": report["date_ar"],
        "title": report["title"],
        "content": report["content"],
        "url": url_for("report", date_str=report["date"], _external=True),
        "pdf_url": url_for("report_pdf", date_str=report["date"], _external=True),
    })


@app.route("/api/v1/stocks")
def api_stocks():
    """List tracked stocks."""
    return jsonify({
        "count": len(STOCK_WATCHLIST),
        "stocks": [
            {
                "ticker": t,
                "name_ar": s["name_ar"],
                "name_en": s["name_en"],
                "sector": s["sector"],
                "yahoo_symbol": f"{t}.SR",
                "url": url_for("stock_detail", ticker=t, _external=True),
            }
            for t, s in STOCK_WATCHLIST.items()
        ],
    })


@app.route("/api/v1/stocks/<ticker>")
def api_stock_detail(ticker):
    """Stock info + recent mentions."""
    stock = STOCK_WATCHLIST.get(ticker)
    if not stock:
        return jsonify({"error": "Stock not found"}), 404

    mentions = get_stock_mentions(ticker)

    return jsonify({
        "ticker": ticker,
        "name_ar": stock["name_ar"],
        "name_en": stock["name_en"],
        "sector": stock["sector"],
        "yahoo_symbol": f"{ticker}.SR",
        "mention_count": len(mentions),
        "mentions": mentions,
    })


@app.route("/api/v1/market")
def api_market():
    """Market overview — latest report summary + stock list."""
    reports = get_reports()
    latest = reports[0] if reports else None

    return jsonify({
        "latest_report": {
            "date": latest["date"],
            "title": latest["title"],
            "preview": latest["preview"],
        } if latest else None,
        "tracked_stocks": len(STOCK_WATCHLIST),
        "total_reports": len(reports),
    })


@app.route("/about")
def about():
    """About page."""
    return render_template("about.html")


if __name__ == "__main__":
    # Ensure reports directory exists
    os.makedirs(REPORTS_DIR, exist_ok=True)
    app.run(host="0.0.0.0", port=5050, debug=True)
