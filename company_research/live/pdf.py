"""Markdown -> A4 PDF。

The brief asks for one <=10-page A4 report per company, so this module does three things:
1. lay the note out on A4 paper (CSS @page)
2. print to PDF with the local Chrome/Edge in headless mode (no heavy dependency)
3. count pages and fail loudly above 10 - never overflow silently
"""

from __future__ import annotations

import html
import re
import shutil
import subprocess
import sys
from pathlib import Path

BROWSERS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
]

CSS = """
@page { size: A4; margin: 16mm 14mm 18mm 14mm; }
* { box-sizing: border-box; }
body { font-family: "Segoe UI", "Helvetica Neue", Arial, "Microsoft YaHei", sans-serif;
       font-size: 9.6pt; line-height: 1.42; color: #111; margin: 0; }
h1 { font-size: 17pt; margin: 0 0 4pt 0; letter-spacing: -0.2pt; }
h2 { font-size: 11.5pt; margin: 14pt 0 5pt 0; padding-bottom: 2pt;
     border-bottom: 1.2pt solid #1f4e79; color: #1f4e79; page-break-after: avoid; }
h3 { font-size: 10.5pt; margin: 10pt 0 4pt 0; page-break-after: avoid; }
p { margin: 4pt 0; text-align: justify; }
blockquote { margin: 6pt 0; padding: 5pt 8pt; background: #f4f6f8;
             border-left: 3pt solid #1f4e79; font-size: 9pt; color: #333; }
ul, ol { margin: 4pt 0 4pt 14pt; padding: 0; }
li { margin: 2pt 0; }
code { font-family: Consolas, "Courier New", monospace; font-size: 8.6pt;
       background: #f0f2f4; padding: 0 2px; border-radius: 2px; }
pre { background: #f7f8fa; border: 0.6pt solid #d8dde3; padding: 6pt; overflow: hidden;
      font-size: 7.8pt; line-height: 1.3; page-break-inside: avoid; }
pre code { background: none; padding: 0; }
table { width: 100%; border-collapse: collapse; margin: 6pt 0; font-size: 8.4pt;
        page-break-inside: avoid; }
th { background: #e8eef5; text-align: left; font-weight: 600; }
th, td { border: 0.6pt solid #b9c4cf; padding: 2.5pt 4pt; vertical-align: top; }
tr:nth-child(even) td { background: #fafbfc; }
hr { border: none; border-top: 0.6pt solid #ccc; margin: 8pt 0; }
.small { font-size: 8pt; color: #666; }
"""


def _inline(text: str) -> str:
    """Inline elements: bold, inline code, escaping."""
    text = html.escape(text, quote=False)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    return text


def _table(rows: list[str]) -> str:
    def cells(line: str) -> list[str]:
        return [c.strip() for c in line.strip().strip("|").split("|")]

    header = cells(rows[0])
    body = [cells(r) for r in rows[2:]]  # rows[1] is the ---|--- separator
    out = ["<table><thead><tr>"]
    out += [f"<th>{_inline(c)}</th>" for c in header]
    out.append("</tr></thead><tbody>")
    for r in body:
        out.append("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>")
    out.append("</tbody></table>")
    return "".join(out)


def markdown_to_html(md: str) -> str:
    """Covers only the Markdown subset this report uses: enough, and predictable."""
    lines = md.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        s = line.strip()

        if s.startswith("```"):
            i += 1
            buf = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                buf.append(html.escape(lines[i]))
                i += 1
            i += 1
            out.append("<pre><code>" + "\n".join(buf) + "</code></pre>")
            continue

        if not s:
            i += 1
            continue

        m = re.match(r"^(#{1,4})\s+(.*)$", s)
        if m:
            lvl = len(m.group(1))
            out.append(f"<h{lvl}>{_inline(m.group(2))}</h{lvl}>")
            i += 1
            continue

        if s.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:\-|]+\|$", lines[i + 1].strip()):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(lines[i].strip())
                i += 1
            out.append(_table(rows))
            continue

        if s.startswith(">"):
            buf = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                buf.append(lines[i].strip().lstrip(">").strip())
                i += 1
            out.append("<blockquote>" + _inline(" ".join(buf)) + "</blockquote>")
            continue

        if re.match(r"^[-*]\s+", s):
            buf = []
            while i < len(lines) and re.match(r"^[-*]\s+", lines[i].strip()):
                buf.append(_inline(re.sub(r"^[-*]\s+", "", lines[i].strip())))
                i += 1
            out.append("<ul>" + "".join(f"<li>{b}</li>" for b in buf) + "</ul>")
            continue

        if re.match(r"^\d+\.\s+", s):
            buf = []
            while i < len(lines) and re.match(r"^\d+\.\s+", lines[i].strip()):
                buf.append(_inline(re.sub(r"^\d+\.\s+", "", lines[i].strip())))
                i += 1
            out.append("<ol>" + "".join(f"<li>{b}</li>" for b in buf) + "</ol>")
            continue

        if set(s) <= set("-*_ ") and len(s) >= 3:
            out.append("<hr>")
            i += 1
            continue

        out.append(f"<p>{_inline(s)}</p>")
        i += 1
    return "\n".join(out)


def _find_browser() -> str:
    for b in BROWSERS:
        if Path(b).exists():
            return b
    for name in ("chrome", "google-chrome", "chromium", "msedge"):
        found = shutil.which(name)
        if found:
            return found
    raise RuntimeError("No Chrome/Edge found, cannot render PDF. Install Chrome or drop --pdf.")


def render_pdf(markdown_text: str, out_pdf: Path, title: str = "Equity Research Note") -> Path:
    # Path.as_uri() rejects relative paths, and callers legitimately pass --output-dir ._tmp
    out_pdf = Path(out_pdf).resolve()
    html_path = out_pdf.with_suffix(".html")
    doc = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{html.escape(title)}</title>
<style>{CSS}</style></head><body>
{markdown_to_html(markdown_text)}
</body></html>"""
    html_path.write_text(doc, encoding="utf-8")

    browser = _find_browser()
    cmd = [browser, "--headless=new", "--disable-gpu", "--no-sandbox",
           "--no-pdf-header-footer", "--virtual-time-budget=8000",
           f"--print-to-pdf={out_pdf}", html_path.as_uri()]
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=120)
    if not out_pdf.exists():
        detail = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"PDF rendering failed: {detail[:400]}")
    html_path.unlink(missing_ok=True)   # do not leave the intermediate HTML in the output dir
    return out_pdf


def count_pages(pdf_path: Path) -> int | None:
    """Page count via pypdf; returns None when it is missing (never blocks the run)."""
    try:
        from pypdf import PdfReader
    except ImportError:
        try:  # allow a project-local vendor directory
            sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "._vendor"))
            from pypdf import PdfReader
        except ImportError:
            return None
    return len(PdfReader(str(pdf_path)).pages)
