#!/usr/bin/env python3
"""Derive the styled company-Docs source for a formal article from its frozen Markdown.

Usage: python3 build_docs_source.py <canonical.md> <docs-source.md>

Sizes, colors and alignment come from assets/kstack-style.v1.json (default profile); nothing
is restated here. Supported Markdown: the three-line masthead, `##`/`###` headings, paragraphs,
`> ` lead quotes, `- ` lists, `---`, images, `图 N：` captions, pipe tables, inline links and
`**bold**`. Everything after a `## 资料…` heading or the closing `---` is set as source notes.

Pipe tables need a header row and a `|---|` separator row, and every row must have the header's
column count. The header row is set bold on the callout background; a `\\|` inside a cell is a
literal pipe. A table directly after a list is refused, because the Docs importer folds such a
table into the last list item: put a paragraph between them.

Known Docs behaviour: bold inside a styled paragraph can be dropped on import. After creating
the document run check_docs_emphasis.py against the fetched JsonML. Table cells avoid the loss
by putting the style on sibling spans instead of on the paragraph.
"""
from __future__ import annotations

import html
import json
import re
import sys
from pathlib import Path

STYLE = json.loads(
    (Path(__file__).resolve().parents[1] / "assets/kstack-style.v1.json").read_text(encoding="utf-8")
)
ROLES = STYLE.get("docs", STYLE)["roles"]
TABLE_HEADER_FILL = STYLE["palette"]["callout"]

DATE = re.compile(r"^\d{4} 年 \d{1,2} 月 \d{1,2} 日$")
IMAGE = re.compile(r"^!\[[^\]]*\]\([^)]+\)$")
CAPTION = re.compile(r"^图 \d+：")
TABLE_RULE_CELL = re.compile(r"^:?-+:?$")
UNESCAPED_PIPE = re.compile(r"(?<!\\)\|")
BOLD_SPAN = re.compile(r"\*\*(.+?)\*\*")


def style(role: str) -> str:
    token = ROLES[role]
    return f'style="font-size: {token["size"]}px; color: {token["color"]};"'


def align(role: str) -> str:
    return f'align="{ROLES[role]["alignment"]}"'


def inline(text: str) -> str:
    out = html.escape(text, quote=False)
    out = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', out)
    out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)
    return out


def paragraph(text: str, role: str = "body") -> str:
    marker = "" if role == "body" else f' data-kstack-role="{role}"'
    return f"<p {align(role)}{marker} {style(role)}>{inline(text)}</p>"


def is_table_block(lines: list[str]) -> bool:
    return all(line.lstrip().startswith("|") for line in lines)


def table_row(line: str) -> list[str]:
    body = line.strip()
    body = body[1:] if body.startswith("|") else body
    body = body[:-1] if body.endswith("|") and not body.endswith("\\|") else body
    return [cell.strip().replace("\\|", "|") for cell in UNESCAPED_PIPE.split(body)]


def link_only(text: str) -> str:
    out = html.escape(text, quote=False)
    return re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', out)


def table_cell(text: str, header: bool) -> str:
    body = style("body")
    if header:
        label = link_only(BOLD_SPAN.sub(r"\1", text))
        return (
            f'<td style="background-color: {TABLE_HEADER_FILL};">'
            f"<p {align('body')}><strong><span {body}>{label}</span></strong></p></td>"
        )
    if not BOLD_SPAN.search(text):
        return f"<td>{paragraph(text)}</td>"
    # The importer drops <strong> inside a styled <p>; keep the style on sibling spans instead.
    spans = []
    for index, part in enumerate(BOLD_SPAN.split(text)):
        if not part:
            continue
        span = f"<span {body}>{link_only(part)}</span>"
        spans.append(f"<strong>{span}</strong>" if index % 2 else span)
    return f"<td><p {align('body')}>{''.join(spans)}</p></td>"


def table(lines: list[str]) -> str:
    rows = [table_row(line) for line in lines]
    if (
        len(rows) < 2
        or len(rows[1]) != len(rows[0])
        or not all(TABLE_RULE_CELL.match(cell) for cell in rows[1])
    ):
        raise SystemExit(f"table needs a header row and a matching |---| separator row: {lines[0][:40]}")
    header, body_rows = rows[0], rows[2:]
    for row in body_rows:
        if len(row) != len(header):
            raise SystemExit(
                f"table row has {len(row)} cells, header has {len(header)}: {' | '.join(row)[:40]}"
            )
    out = ["<table>", "<tr>" + "".join(table_cell(cell, True) for cell in header) + "</tr>"]
    out += ["<tr>" + "".join(table_cell(cell, False) for cell in row) + "</tr>" for row in body_rows]
    out.append("</table>")
    return "\n".join(out)


def build(source: str) -> str:
    blocks = [b.strip() for b in re.split(r"\n\s*\n", source.strip()) if b.strip()]
    out: list[str] = []
    in_sources = False
    seen_h1 = False
    masthead_pending = 0  # 2 -> subtitle next, 1 -> date next

    for block in blocks:
        lines = block.split("\n")
        if seen_h1 and masthead_pending == 0 and is_table_block(lines):
            if out and out[-1].startswith("<ul>"):
                raise SystemExit(
                    "a table directly after a list is folded into the last list item on import; "
                    "put a paragraph between them"
                )
            out.append(table(lines))
            continue
        if block.startswith("# ") and not seen_h1:
            seen_h1 = True
            masthead_pending = 2
            out.append(f"<h1 {align('h1')} {style('h1')}>{inline(block[2:].strip())}</h1>")
            continue
        if masthead_pending == 2:
            masthead_pending = 1
            out.append(paragraph(block.lstrip("> ").strip(), "subtitle"))
            continue
        if masthead_pending == 1:
            if not DATE.match(block):
                raise SystemExit(f"expected publication date, got: {block[:40]}")
            masthead_pending = 0
            out.append(paragraph(block, "date"))
            out.append("<hr>")
            continue
        if block.startswith("## "):
            title = block[3:].strip()
            in_sources = title.startswith("资料")
            out.append(f"<h2 {align('h2')} {style('h2')}>{inline(title)}</h2>")
            continue
        if block.startswith("### "):
            out.append(f"<h3 {align('h3')} {style('h3')}>{inline(block[4:].strip())}</h3>")
            continue
        if block == "---":
            out.append("<hr>")
            in_sources = True  # everything after the closing rule is a source/material note
            continue
        if IMAGE.match(block):
            out.append(block)
            continue
        if all(line.startswith("> ") for line in lines):
            text = " ".join(line[2:].strip() for line in lines)
            out.append(f"<blockquote>{paragraph(text, 'lead')}</blockquote>")
            continue
        if all(line.startswith("- ") for line in lines):
            items = "\n".join(
                f"<li {align('list')} {style('list')}>{inline(line[2:].strip())}</li>" for line in lines
            )
            out.append(f"<ul>\n{items}\n</ul>")
            continue
        text = " ".join(line.strip() for line in lines)
        if CAPTION.match(text):
            out.append(paragraph(text, "caption"))
        elif in_sources:
            out.append(paragraph(text, "source"))
        else:
            out.append(paragraph(text))
    return "\n\n".join(out) + "\n"


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    dst.write_text(build(src.read_text(encoding="utf-8")), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
