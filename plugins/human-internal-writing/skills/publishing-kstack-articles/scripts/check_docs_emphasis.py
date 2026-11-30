#!/usr/bin/env python3
"""Check that every bold span of the canonical Markdown is still bold in the published Docs.

Docs can drop inline bold inside a styled paragraph on import while the text stays intact,
so a body readback that matches character for character does not prove emphasis survived.

  check        --markdown <canonical.md> --jsonml <fetched.json> [--json]
  repair-ops   --markdown <canonical.md> --jsonml <fetched.json> --output <ops.json>

`repair-ops` writes emphasis-only `replace` ops: the text leaf that holds a lost span is split
in three and the middle part gets `bold`; every other attribute and all text are kept. Apply
them with `word +update-jsonml --base-version <fetched version>` after a dry run.
The report gives counts only and never quotes document text.
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from pathlib import Path
from typing import Any

BOLD_RE = re.compile(r"\*\*(.+?)\*\*", re.DOTALL)
LINK_RE = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")


def squash(value: str) -> str:
    return re.sub(r"\s+", "", value)


def markdown_bold_spans(markdown: str) -> list[str]:
    spans = [LINK_RE.sub(lambda m: m.group(1), span) for span in BOLD_RE.findall(markdown)]
    return [span for span in spans if squash(span)]


def blocks_of(payload: Any) -> tuple[list[list[Any]], int]:
    result = payload["data"]["result"] if "data" in payload else payload
    return [b for b in result["body"][2:] if isinstance(b, list)], int(result.get("version", 0))


def leaves(block: list[Any]) -> list[list[Any]]:
    return [n for n in block[2:] if isinstance(n, list) and n and n[0] == "text" and isinstance(n[2], str)]


def bold_runs(block: list[Any]) -> list[str]:
    runs, current = [], ""
    for leaf in leaves(block):
        if isinstance(leaf[1], dict) and leaf[1].get("bold") is True:
            current += leaf[2]
        elif current:
            runs.append(current)
            current = ""
    if current:
        runs.append(current)
    return runs


def missing_spans(markdown: str, blocks: list[list[Any]]) -> list[str]:
    remote = [squash(run) for block in blocks for run in bold_runs(block)]
    return [span for span in markdown_bold_spans(markdown) if not any(squash(span) in run for run in remote)]


def repair_ops(markdown: str, blocks: list[list[Any]]) -> tuple[list[dict[str, Any]], int]:
    """Return (ops, unresolved). A span is repairable when exactly one text leaf contains it."""
    patched: dict[str, list[Any]] = {}
    unresolved = 0
    for span in missing_spans(markdown, blocks):
        hits = []
        for block in blocks:
            current = patched.get(block[1].get("id"), block)
            for index, node in enumerate(current):
                if index >= 2 and isinstance(node, list) and node and node[0] == "text" and node[2].count(span) == 1:
                    hits.append((block[1].get("id"), index))
        if len(hits) != 1 or not hits[0][0]:
            unresolved += 1
            continue
        block_id, index = hits[0]
        current = patched.setdefault(block_id, copy.deepcopy(next(b for b in blocks if b[1].get("id") == block_id)))
        attrs, value = current[index][1], current[index][2]
        start = value.index(span)
        parts = []
        if value[:start]:
            parts.append(["text", dict(attrs), value[:start]])
        parts.append(["text", {**attrs, "bold": True}, span])
        if value[start + len(span):]:
            parts.append(["text", dict(attrs), value[start + len(span):]])
        current[index:index + 1] = parts
    return [{"op": "replace", "anchor": block_id, "content": [block]} for block_id, block in patched.items()], unresolved


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("check", "repair-ops"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--markdown", required=True, type=Path)
        cmd.add_argument("--jsonml", required=True, type=Path)
        if name == "check":
            cmd.add_argument("--json", action="store_true")
        else:
            cmd.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        markdown = args.markdown.read_text(encoding="utf-8")
        blocks, version = blocks_of(json.loads(args.jsonml.read_text(encoding="utf-8")))
    except (OSError, KeyError, TypeError, json.JSONDecodeError):
        print(json.dumps({"ok": False, "error": "emphasis input is invalid or unreadable"}))
        return 1
    expected = len(markdown_bold_spans(markdown))
    missing = missing_spans(markdown, blocks)
    report: dict[str, Any] = {
        "schema_version": "kstack.docs-emphasis-check.v1",
        "ok": not missing,
        "bold_spans_expected": expected,
        "bold_spans_missing": len(missing),
        "structure_version": version,
    }
    if args.command == "repair-ops":
        ops, unresolved = repair_ops(markdown, blocks)
        args.output.write_text(json.dumps(ops, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        report.update({"ok": unresolved == 0, "repair_ops": len(ops), "unresolved": unresolved, "ops_path": args.output.name})
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
