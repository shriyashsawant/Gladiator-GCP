"""Rebuild the policy PDFs after editing `sources/policies/`. Needs Google Chrome.

python3 dataset/sources/make_policy_pdfs.py
"""

import html
import os
import re
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).parent
TARGET = HERE.parent / "rag" / "policies"
CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")

STYLE = """
@page { size: A4; margin: 20mm; }
body { font: 11pt/1.5 Helvetica, Arial, sans-serif; color: #1f2937;
       font-variant-ligatures: none; }  /* keeps "fi" as two letters in the text */
h1 { font-size: 18pt; border-bottom: 3px solid #1d4ed8; padding-bottom: 6px; }
h2 { font-size: 12.5pt; color: #1d4ed8; margin: 16px 0 4px; break-after: avoid; }
table { border-collapse: collapse; width: 100%; }
td, th { border: 1px solid #cbd5e1; padding: 5px 8px; text-align: left; }
"""


def to_html(markdown: str) -> str:
    """Only what the policies use: headings, paragraphs, bullet lists and tables."""
    blocks = []
    for block in re.split(r"\n\s*\n|(?m:^(?=## ))", markdown.strip()):
        lines = block.strip().splitlines()
        if not lines:
            continue
        if lines[0].startswith("#"):
            level = len(lines[0]) - len(lines[0].lstrip("#"))
            blocks.append(f"<h{level}>{html.escape(lines[0].lstrip('# '))}</h{level}>")
            lines = lines[1:]
        if not lines:
            continue
        if lines[0].startswith("- "):
            items = "".join(f"<li>{html.escape(line[2:])}</li>" for line in lines)
            blocks.append(f"<ul>{items}</ul>")
        elif lines[0].startswith("|"):
            rows = [line.strip("|").split("|") for line in lines if "---" not in line]
            cells = "".join(
                "<tr>" + "".join(f"<td>{html.escape(c.strip())}</td>" for c in row) + "</tr>"
                for row in rows
            )
            blocks.append(f"<table>{cells}</table>")
        else:
            blocks.append(f"<p>{html.escape(' '.join(lines))}</p>")
    return f"<!doctype html><meta charset='utf-8'><style>{STYLE}</style>" + "".join(blocks)


with tempfile.TemporaryDirectory() as work:
    for source in sorted((HERE / "policies").glob("*.md")):
        page = Path(work) / f"{source.stem}.html"
        page.write_text(to_html(source.read_text()))
        subprocess.run(
            [
                CHROME,
                "--headless",
                "--disable-gpu",
                "--no-pdf-header-footer",
                f"--user-data-dir={work}/profile",
                f"--print-to-pdf={TARGET / (source.stem + '.pdf')}",
                page.as_uri(),
            ],
            check=True,
            capture_output=True,
            timeout=60,
        )
        print("wrote", source.stem + ".pdf")
