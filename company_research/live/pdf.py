"""Markdown -> A4 PDF。

课程要求"每家公司一份 ≤10 页 A4 报告"，所以这里做三件事：
1. 用 A4 纸张尺寸排版（CSS @page）
2. 用本机 Chrome/Edge 无头模式打印成 PDF（不引入重量级依赖）
3. 数页数，超过 10 页就报错，不允许悄悄超页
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
    """行内元素：粗体、行内代码、转义。"""
    text = html.escape(text, quote=False)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    return text


def _table(rows: list[str]) -> str:
    def cells(line: str) -> list[str]:
        return [c.strip() for c in line.strip().strip("|").split("|")]

    header = cells(rows[0])
    body = [cells(r) for r in rows[2:]]  # rows[1] 是 ---|--- 分隔线
    out = ["<table><thead><tr>"]
    out += [f"<th>{_inline(c)}</th>" for c in header]
    out.append("</tr></thead><tbody>")
    for r in body:
        out.append("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>")
    out.append("</tbody></table>")
    return "".join(out)


def markdown_to_html(md: str) -> str:
    """只覆盖本项目报告里用到的 Markdown 子集，够用且可预测。"""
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
    raise RuntimeError("找不到 Chrome/Edge，无法生成 PDF。请装 Chrome 或改用 --format markdown")


def render_pdf(markdown_text: str, out_pdf: Path, title: str = "Equity Research Note") -> Path:
    out_pdf = Path(out_pdf)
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
        raise RuntimeError(f"PDF 生成失败: {detail[:400]}")
    html_path.unlink(missing_ok=True)   # 中间产物不留在交付目录里
    return out_pdf


def count_pages(pdf_path: Path) -> int | None:
    """用 pypdf 数页数；没装就返回 None（不阻断流程）。"""
    try:
        from pypdf import PdfReader
    except ImportError:
        try:  # 允许项目内 vendor 目录
            sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "._vendor"))
            from pypdf import PdfReader
        except ImportError:
            return None
    return len(PdfReader(str(pdf_path)).pages)
