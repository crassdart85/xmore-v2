"""
Xmore KSA — Tadawul Weekly AI Analyst
Landing page + report archive
"""
import os
import json
import glob
from datetime import datetime
from flask import Flask, render_template, abort, url_for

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


@app.route("/about")
def about():
    """About page."""
    return render_template("about.html")


if __name__ == "__main__":
    # Ensure reports directory exists
    os.makedirs(REPORTS_DIR, exist_ok=True)
    app.run(host="0.0.0.0", port=5050, debug=True)
