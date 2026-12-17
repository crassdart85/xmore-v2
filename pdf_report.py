"""
Xmore KSA — Branded Arabic PDF Report Generator
Converts weekly_YYYY-MM-DD.txt reports to styled Arabic RTL PDFs
using WeasyPrint.

Usage:
    python pdf_report.py                       # Latest report
    python pdf_report.py 2026-12-18            # Specific date
    python pdf_report.py --all                 # All reports
"""

import os
import sys
import glob
import html
from datetime import datetime
from weasyprint import HTML

# ── Paths ──────────────────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REPORTS_DIR = os.path.join(BASE_DIR, "data", "reports")
PDF_DIR = os.path.join(BASE_DIR, "data", "pdfs")

# ── Brand palette (matches web_ksa) ───────────────────────────
NAVY = "#0A1628"
NAVY_LIGHT = "#111D31"
TEAL = "#00C9A7"
TEAL_DARK = "#00A88C"
GOLD = "#FFB800"
WHITE = "#FFFFFF"
TEXT_SECONDARY = "#8A9BB5"

# ── Arabic month names ────────────────────────────────────────
MONTHS_AR = [
    "يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
    "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"
]


def format_date_ar(dt):
    """Format date in Arabic: 18 ديسمبر 2026."""
    return f"{dt.day} {MONTHS_AR[dt.month - 1]} {dt.year}"


def report_text_to_html_body(text):
    """Convert markdown-ish report text to styled HTML body content."""
    lines = text.strip().split("\n")
    parts = []

    for line in lines:
        stripped = line.strip()
        if not stripped:
            parts.append('<div class="spacer"></div>')
        elif stripped.startswith("### "):
            parts.append(f'<h3>{html.escape(stripped[4:])}</h3>')
        elif stripped.startswith("## "):
            parts.append(f'<h2>{html.escape(stripped[3:])}</h2>')
        elif stripped.startswith("# "):
            # Skip the main title — we render it in the header
            continue
        elif stripped.startswith("---"):
            parts.append('<hr>')
        elif stripped.startswith("- ") or stripped.startswith("• "):
            content = html.escape(stripped[2:])
            parts.append(f'<div class="bullet-item"><span class="bullet-mark">◂</span> {content}</div>')
        elif stripped.startswith("\u0001F916") or stripped.startswith("\u26A0") or "ليس توصية" in stripped:
            parts.append(f'<div class="disclaimer-inline">{html.escape(stripped)}</div>')
        else:
            parts.append(f'<p>{html.escape(stripped)}</p>')

    return "\n".join(parts)


def build_pdf_html(title, date_str, date_ar, body_html):
    """Build complete HTML document for WeasyPrint rendering."""
    return f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8">
<style>
/* ── Page setup ─────────────────────────────── */
@page {{
    size: A4;
    margin: 25mm 20mm 30mm 20mm;

    @top-center {{
        content: "";
    }}

    @bottom-center {{
        content: "صفحة " counter(page) " من " counter(pages);
        font-family: 'IBM Plex Sans Arabic', 'Noto Sans Arabic', 'Arial', sans-serif;
        font-size: 9pt;
        color: {TEXT_SECONDARY};
    }}
}}

@page :first {{
    margin-top: 20mm;
}}

/* ── Typography ─────────────────────────────── */
body {{
    font-family: 'IBM Plex Sans Arabic', 'Noto Sans Arabic', 'Arial', sans-serif;
    direction: rtl;
    color: #2D2D3A;
    font-size: 11pt;
    line-height: 1.9;
}}

/* ── Header / Masthead ──────────────────────── */
.masthead {{
    text-align: center;
    padding-bottom: 16pt;
    margin-bottom: 20pt;
    border-bottom: 3pt solid {TEAL};
}}

.logo-line {{
    font-size: 22pt;
    font-weight: 800;
    color: {NAVY};
    letter-spacing: -0.5px;
    margin-bottom: 4pt;
}}

.logo-line .x {{
    color: {TEAL};
}}

.logo-subtitle {{
    font-size: 10pt;
    color: {TEXT_SECONDARY};
    letter-spacing: 1px;
}}

.report-title {{
    font-size: 18pt;
    font-weight: 700;
    color: {NAVY};
    margin-top: 16pt;
    margin-bottom: 6pt;
}}

.report-date {{
    font-size: 11pt;
    color: {TEAL_DARK};
    font-weight: 600;
}}

/* ── Section headings ───────────────────────── */
h2 {{
    font-size: 15pt;
    font-weight: 700;
    color: {NAVY};
    margin-top: 22pt;
    margin-bottom: 10pt;
    padding-bottom: 6pt;
    border-bottom: 2pt solid {TEAL};
    page-break-after: avoid;
}}

h3 {{
    font-size: 13pt;
    font-weight: 700;
    color: {TEAL_DARK};
    margin-top: 16pt;
    margin-bottom: 8pt;
    padding-right: 10pt;
    border-right: 3pt solid {GOLD};
    page-break-after: avoid;
}}

/* ── Body text ──────────────────────────────── */
p {{
    margin-bottom: 8pt;
    text-align: justify;
}}

.spacer {{
    height: 6pt;
}}

.bullet-item {{
    margin-bottom: 6pt;
    padding-right: 16pt;
    text-indent: -14pt;
}}

.bullet-mark {{
    color: {TEAL};
    font-weight: 700;
    margin-left: 6pt;
}}

hr {{
    border: none;
    border-top: 1pt solid #E0E0E0;
    margin: 18pt 0;
}}

/* ── Stock spotlight cards ──────────────────── */
h3 + p {{
    /* Stock data line following a stock name heading */
}}

/* ── Disclaimer ─────────────────────────────── */
.disclaimer-inline {{
    background: #FFF8E6;
    border: 1pt solid #FFE0A0;
    border-radius: 6pt;
    padding: 10pt 14pt;
    font-size: 9.5pt;
    color: #8B6914;
    margin-top: 20pt;
    text-align: center;
    line-height: 1.7;
}}

/* ── Footer disclaimer (every page) ─────────── */
.page-footer {{
    position: fixed;
    bottom: -20mm;
    left: 0;
    right: 0;
    text-align: center;
    font-size: 8pt;
    color: {TEXT_SECONDARY};
    padding-top: 6pt;
    border-top: 0.5pt solid #E0E0E0;
}}

/* ── Info box styling ───────────────────────── */
.info-box {{
    background: #F4FDFB;
    border: 1pt solid #B8EDE2;
    border-radius: 6pt;
    padding: 12pt 16pt;
    margin: 12pt 0;
}}

</style>
</head>
<body>

<!-- Masthead -->
<div class="masthead">
    <div class="logo-line"><span class="x">X</span>&more</div>
    <div class="logo-subtitle">TADAWUL AI ANALYST</div>
    <div class="report-title">{html.escape(title)}</div>
    <div class="report-date">{html.escape(date_ar)}</div>
</div>

<!-- Report Body -->
{body_html}

<!-- Fixed footer on every page -->
<div class="page-footer">
    تقرير تحليلي آلي من منصة إكسمور — ليس توصية استثمارية &bull; جميع البيانات مستقاة من مصادر عامة وقد تحتوي على أخطاء
</div>

</body>
</html>"""


def generate_pdf(report_path, output_path=None):
    """
    Generate a branded PDF from a weekly report text file.

    Args:
        report_path: Path to weekly_YYYY-MM-DD.txt
        output_path: Where to save the PDF (auto-generated if None)

    Returns:
        Path to the generated PDF file.
    """
    # Read report text
    with open(report_path, "r", encoding="utf-8") as f:
        content = f.read()

    # Extract metadata from filename
    filename = os.path.basename(report_path)
    date_str = filename.replace("weekly_", "").replace(".txt", "")
    try:
        date_obj = datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError:
        date_obj = datetime.now()

    date_ar = format_date_ar(date_obj)

    # Extract title from first line
    lines = content.strip().split("\n")
    title = lines[0].strip("# ").strip() if lines else f"تقرير {date_str}"

    # Convert body to HTML
    body_html = report_text_to_html_body(content)

    # Build full HTML document
    full_html = build_pdf_html(title, date_str, date_ar, body_html)

    # Determine output path
    if output_path is None:
        os.makedirs(PDF_DIR, exist_ok=True)
        output_path = os.path.join(PDF_DIR, f"xmore_weekly_{date_str}.pdf")

    # Render PDF
    html_doc = HTML(string=full_html)
    html_doc.write_pdf(output_path)

    return output_path


def generate_all():
    """Generate PDFs for all report files."""
    if not os.path.isdir(REPORTS_DIR):
        print("No reports directory found.")
        return []

    report_files = sorted(glob.glob(os.path.join(REPORTS_DIR, "weekly_*.txt")))
    if not report_files:
        print("No reports found.")
        return []

    generated = []
    for report_path in report_files:
        try:
            pdf_path = generate_pdf(report_path)
            print(f"  OK  {os.path.basename(report_path)} -> {os.path.basename(pdf_path)}")
            generated.append(pdf_path)
        except Exception as e:
            print(f"  FAIL  {os.path.basename(report_path)}: {e}")

    return generated


# ── CLI entry point ───────────────────────────────────────────
if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--all":
        print("Generating PDFs for all reports...")
        pdfs = generate_all()
        print(f"\nDone — {len(pdfs)} PDF(s) generated in data/pdfs/")

    elif len(sys.argv) > 1:
        # Specific date
        date_arg = sys.argv[1]
        txt_path = os.path.join(REPORTS_DIR, f"weekly_{date_arg}.txt")
        if not os.path.isfile(txt_path):
            print(f"Report not found: {txt_path}")
            sys.exit(1)
        pdf = generate_pdf(txt_path)
        print(f"Generated: {pdf}")

    else:
        # Latest report
        report_files = sorted(glob.glob(os.path.join(REPORTS_DIR, "weekly_*.txt")))
        if not report_files:
            print("No reports found in data/reports/")
            sys.exit(1)
        latest = report_files[-1]
        pdf = generate_pdf(latest)
        print(f"Generated: {pdf}")
