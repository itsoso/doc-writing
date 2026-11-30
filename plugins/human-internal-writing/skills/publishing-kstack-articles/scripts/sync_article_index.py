#!/usr/bin/env python3
"""Plan and verify the maintained article-index update for one newly published article.

The script never calls Docs. `plan` reads a fetched JsonML preimage and writes the
ops file, the expected body, an expected Markdown rendering for the form validators,
and a change plan. `verify` compares a fresh post-write JsonML fetch with that plan.

One publication is: one list item at the head of `最近更新` (older items beyond the
limit leave that section and stay under their mainline), one list item under the
owning mainline, and the page metadata (masthead date, 更新时间, article count,
本次更新 log trimmed to the latest three).
"""

from __future__ import annotations

import argparse
import collections
import copy
import datetime
import json
import re
import sys
from pathlib import Path
from typing import Any

RECENT_HEADING = "最近更新"
RECENT_MAX = 8
LOG_PREFIX = "本次更新｜"
LOG_MAX = 3
UPDATED_PREFIX = "更新时间｜"
MASTHEAD_DATE_RE = re.compile(r"^\d{4} 年 \d{1,2} 月 \d{1,2} 日$")
COUNT_RE = re.compile(r"(本页当前列出 )(\d+)( 篇)")
DATE_RE = re.compile(r"^\d{4}\.\d{2}\.\d{2}$")
PLACEMENT_LABELS = {"continue": "继续阅读", "first": "首选阅读"}

Block = list[Any]


class PlanError(ValueError):
    """The preimage or the request cannot be turned into a safe update."""


def body_blocks(payload: Any) -> tuple[dict[str, Any], list[Block], int]:
    result = payload["data"]["result"] if "data" in payload else payload
    body = result["body"]
    root = body[1] if len(body) > 1 and isinstance(body[1], dict) else {}
    return root, [block for block in body[2:] if isinstance(block, list)], int(result.get("version", 0))


def leaves(block: Block) -> list[Block]:
    return [node for node in block[2:] if isinstance(node, list) and node and node[0] == "text"]


def text(block: Block) -> str:
    return "".join(node[2] for node in leaves(block))


def link_leaves(block: Block) -> list[Block]:
    return [node for node in leaves(block) if isinstance(node[1], dict) and node[1].get("link")]


def urls(blocks: list[Block]) -> list[str]:
    return [node[1]["link"]["url"] for block in blocks for node in link_leaves(block)]


def is_rule(block: Block) -> bool:
    return any(
        isinstance(node, list) and node and node[0] == "custom" and node[1].get("kind") == "dividerLine"
        for node in block[2:]
    )


def is_heading(block: Block) -> bool:
    return bool(re.fullmatch(r"h[1-6]", str(block[0])))


def is_list(block: Block) -> bool:
    return isinstance(block[1], dict) and "list" in block[1]


def section_after(blocks: list[Block], start: int) -> int:
    """Index of the first block after `start` that ends its section."""
    for index in range(start + 1, len(blocks)):
        if is_rule(blocks[index]) or is_heading(blocks[index]):
            return index
    return len(blocks)


def jsonml_to_markdown(blocks: list[Block]) -> str:
    """Render enough Markdown for the index form validators: headings, lists, links, rules."""
    out: list[str] = []
    for block in blocks:
        if is_rule(block):
            out.append("---")
            continue
        parts = []
        for node in block[2:]:
            if not isinstance(node, list) or not node:
                continue
            if node[0] == "text":
                link = node[1].get("link") if isinstance(node[1], dict) else None
                parts.append(f"[{node[2]}]({link['url']})" if link else node[2])
            elif node[0] == "image":
                parts.append("![图片](image)")
        line = "".join(parts)
        if is_heading(block):
            out.append(f"{'#' * int(block[0][1])} {line}")
        elif is_list(block):
            out.append(f"- {line}")
        elif line:
            out.append(line)
    rendered: list[str] = []
    for index, line in enumerate(out):
        rendered.append(line)
        tight = line.startswith("- ") and index + 1 < len(out) and out[index + 1].startswith("- ")
        rendered.append("" if not tight else None)  # type: ignore[arg-type]
    return "\n".join(item for item in rendered if item is not None) + "\n"


def canonical_block(block: Block) -> Block:
    """A block without its id and without false-valued leaf flags.

    Docs assigns ids to new blocks and drops redundant `false` flags (for example
    `"code": false`) when it saves a replaced block, so neither is a content change.
    """
    out: Block = [block[0], {key: value for key, value in block[1].items() if key != "id"}]
    for node in block[2:]:
        if isinstance(node, list) and node and node[0] == "text" and isinstance(node[1], dict):
            out.append(["text", {k: v for k, v in node[1].items() if v is not False}, *node[2:]])
        else:
            out.append(node)
    return out


def _list_item(template: Block, segments: list[tuple[str, str | None]]) -> Block:
    """Build a list item whose leaves copy the template's attributes, without an id."""
    attrs = {key: copy.deepcopy(value) for key, value in template[1].items() if key != "id"}
    plain = next((dict(node[1]) for node in leaves(template) if not node[1].get("link")), {})
    linked = copy.deepcopy(link_leaves(template)[0][1])
    item: Block = ["p", attrs]
    for value, url in segments:
        if url is None:
            item.append(["text", dict(plain), value])
        else:
            leaf = copy.deepcopy(linked)
            leaf["link"] = {"url": url}
            item.append(["text", leaf, value])
    return item


def _retext(block: Block, new_text: str) -> Block:
    replacement = copy.deepcopy(block)
    nodes = leaves(replacement)
    if len(nodes) != 1:
        raise PlanError("a metadata paragraph no longer has exactly one text leaf")
    nodes[0][2] = new_text
    return replacement


def build_plan(payload: Any, article: dict[str, str], *, recent_max: int = RECENT_MAX) -> dict[str, Any]:
    root, blocks, version = body_blocks(payload)
    if version <= 0:
        raise PlanError("the preimage has no structure version to use as --base-version")
    for field in ("url", "title", "mainline", "date", "recent_summary", "mainline_summary"):
        if not article.get(field, "").strip():
            raise PlanError(f"missing article field: {field}")
    if not DATE_RE.match(article["date"]):
        raise PlanError("the article date must be YYYY.MM.DD")
    datetime.date(*(int(part) for part in article["date"].split(".")))
    if not re.fullmatch(r"\d{2}", article["mainline"]):
        raise PlanError("the mainline must be a two-digit number")
    placement = article.get("placement", "continue")
    if placement not in PLACEMENT_LABELS:
        raise PlanError("placement must be `continue` or `first`")
    url, title = article["url"], article["title"]
    if url in urls(blocks):
        raise PlanError("the article URL is already present in the index")

    ops: list[dict[str, Any]] = []
    removed_ids: set[str] = set()
    replaced: dict[str, Block] = {}
    inserted_after: dict[str, list[Block]] = collections.defaultdict(list)

    # 1. 最近更新: one list, new article first, at most `recent_max` items.
    head = next((i for i, b in enumerate(blocks) if b[0] == "h2" and text(b) == RECENT_HEADING), None)
    if head is None:
        raise PlanError(f"the index has no `{RECENT_HEADING}` heading")
    recent = blocks[head + 1:section_after(blocks, head)]
    if not recent or not all(is_list(b) and len(link_leaves(b)) == 1 for b in recent):
        raise PlanError(
            f"`{RECENT_HEADING}` is not a single list of article items; normalize the section first"
        )
    new_recent = _list_item(
        recent[0],
        [(f"主线 {article['mainline']}｜", None), (title, url),
         (f" — {article['date']} · {article['recent_summary'].strip()}", None)],
    )
    inserted_after[blocks[head][1]["id"]].append(new_recent)
    dropped = recent[max(recent_max - 1, 0):]
    removed_ids.update(block[1]["id"] for block in dropped)

    # 2. Owning mainline: list item right after the placement label.
    main = next(
        (i for i, b in enumerate(blocks) if b[0] == "h2" and text(b).startswith(f"{article['mainline']}｜")),
        None,
    )
    if main is None:
        raise PlanError("the owning mainline heading was not found")
    main_end = next((i for i in range(main + 1, len(blocks)) if is_heading(blocks[i]) or is_rule(blocks[i])), len(blocks))
    label = next(
        (i for i in range(main + 1, main_end) if text(blocks[i]) == PLACEMENT_LABELS[placement]), None
    )
    if label is None:
        raise PlanError(f"the mainline has no `{PLACEMENT_LABELS[placement]}` label")
    section_items = [b for b in blocks[main + 1:main_end] if is_list(b) and len(link_leaves(b)) == 1]
    template = section_items[0] if section_items else recent[0]
    new_main = _list_item(
        template, [(title, url), (f" — {article['date']} · {article['mainline_summary'].strip()}", None)]
    )
    inserted_after[blocks[label][1]["id"]].append(new_main)

    # 3. Page metadata.
    year, month, day = (int(part) for part in article["date"].split("."))
    masthead = next((b for b in blocks[:6] if MASTHEAD_DATE_RE.match(text(b))), None)
    updated = next((b for b in blocks if text(b).startswith(UPDATED_PREFIX)), None)
    count = next((b for b in blocks if COUNT_RE.search(text(b))), None)
    logs = [b for b in blocks if text(b).startswith(LOG_PREFIX)]
    if not (masthead and updated and count and logs):
        raise PlanError("masthead date, 更新时间, article count, or 本次更新 log is missing")
    replaced[masthead[1]["id"]] = _retext(masthead, f"{year} 年 {month} 月 {day} 日")
    replaced[updated[1]["id"]] = _retext(updated, f"{UPDATED_PREFIX}{article['date']}")
    old_count = int(COUNT_RE.search(text(count)).group(2))  # type: ignore[union-attr]
    replaced[count[1]["id"]] = _retext(
        count, COUNT_RE.sub(lambda m: f"{m.group(1)}{old_count + 1}{m.group(3)}", text(count), count=1)
    )
    placement_word = PLACEMENT_LABELS[placement]
    log_template = logs[-1]
    new_log = _retext(
        log_template,
        f"{LOG_PREFIX}{article['date']} · 新增《{title}》，归入主线 {article['mainline']} {placement_word}"
        "并列入「最近更新」首位；已有主线顺序与历史文章不变。",
    )
    new_log[1] = {key: value for key, value in new_log[1].items() if key != "id"}
    inserted_after[log_template[1]["id"]].append(new_log)
    removed_ids.update(block[1]["id"] for block in logs[: max(len(logs) + 1 - LOG_MAX, 0)])
    if log_template[1]["id"] in removed_ids:
        raise PlanError("the 本次更新 log limit would delete the insertion anchor")

    # Inserts first: within one batch a replaced block can no longer be used as an anchor.
    for anchor, content in inserted_after.items():
        ops.append({"op": "insert", "anchor": anchor, "content": content})
    for anchor, block in replaced.items():
        ops.append({"op": "replace", "anchor": anchor, "content": [block]})
    for block in blocks:
        if block[1].get("id") in removed_ids:
            ops.append({"op": "delete", "anchor": block[1]["id"]})

    expected: list[Block] = []
    for block in blocks:
        block_id = block[1].get("id")
        if block_id not in removed_ids:
            expected.append(replaced.get(block_id, block))
        expected.extend(inserted_after.get(block_id, []))

    dropped_urls = urls(dropped)
    still_listed = urls([b for b in expected if b[1].get("id") not in {d[1]["id"] for d in dropped}])
    orphaned = [u for u in dropped_urls if u not in still_listed]
    if orphaned:
        raise PlanError("an article leaving 最近更新 has no entry under any mainline")
    return {
        "ops": ops,
        "expected_body": expected,
        "expected_markdown": jsonml_to_markdown(expected),
        "plan": {
            "schema_version": "kstack.index-sync-plan.v1",
            "base_version": version,
            "paper": root.get("paper"),
            "article": {key: article[key] for key in ("url", "title", "mainline", "date")},
            "placement": placement_word,
            "recent_updates": {"before": len(recent), "after": len(recent) + 1 - len(dropped), "left_section": len(dropped), "limit": recent_max},
            "article_count": f"{old_count} -> {old_count + 1}",
            "log_entries": {"before": len(logs), "after": min(len(logs) + 1, LOG_MAX)},
            "blocks": {"before": len(blocks), "after": len(expected)},
            "changed_or_removed_ids": sorted(set(replaced) | removed_ids),
            "dropped_recent_urls": dropped_urls,
        },
    }


def verify(pre: Any, post: Any, expected: list[Block], plan: dict[str, Any]) -> dict[str, Any]:
    _, pre_blocks, pre_version = body_blocks(pre)
    post_root, post_blocks, post_version = body_blocks(post)
    strip = canonical_block
    url = plan["article"]["url"]
    changed = set(plan["changed_or_removed_ids"])
    post_by_id = {block[1].get("id"): block for block in post_blocks}
    pre_urls, post_urls = collections.Counter(urls(pre_blocks)), collections.Counter(urls(post_blocks))
    dropped = collections.Counter(plan["dropped_recent_urls"])
    head = next(i for i, b in enumerate(post_blocks) if b[0] == "h2" and text(b) == RECENT_HEADING)
    recent = post_blocks[head + 1:section_after(post_blocks, head)]
    custom = lambda blocks: [b for b in blocks if any(isinstance(n, list) and n and n[0] != "text" for n in b[2:])]  # noqa: E731
    checks = {
        "version_advanced": post_version > pre_version == plan["base_version"],
        "body_equals_expected_ignoring_new_ids": [strip(b) for b in post_blocks] == [strip(b) for b in expected],
        "untouched_blocks_identical": all(
            post_by_id.get(b[1].get("id")) == b for b in pre_blocks if b[1].get("id") not in changed
        ),
        "new_url_exactly_twice": post_urls[url] == 2 and pre_urls[url] == 0,
        "no_article_lost": all(post_urls[u] >= 1 for u in pre_urls),
        "only_expected_link_changes": post_urls == pre_urls - dropped + collections.Counter({url: 2}),
        "new_article_first_in_recent_updates": urls(recent[:1]) == [url],
        "recent_updates_within_limit": len(recent) <= plan["recent_updates"]["limit"] and all(is_list(b) for b in recent),
        "paper_unchanged": post_root.get("paper") == plan["paper"],
        "custom_blocks_preserved": custom(pre_blocks) == custom(post_blocks),
    }
    return {
        "schema_version": "kstack.index-sync-verification.v1",
        "pre_version": pre_version,
        "post_version": post_version,
        "checks": checks,
        "ok": all(checks.values()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("plan")
    plan.add_argument("--preimage", required=True, type=Path)
    plan.add_argument("--out-dir", required=True, type=Path)
    plan.add_argument("--url", required=True)
    plan.add_argument("--title", required=True)
    plan.add_argument("--mainline", required=True)
    plan.add_argument("--date", required=True)
    plan.add_argument("--recent-summary", required=True)
    plan.add_argument("--mainline-summary", required=True)
    plan.add_argument("--placement", choices=sorted(PLACEMENT_LABELS), default="continue")
    check = sub.add_parser("verify")
    check.add_argument("--preimage", required=True, type=Path)
    check.add_argument("--postimage", required=True, type=Path)
    check.add_argument("--work-dir", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.command == "plan":
            built = build_plan(
                json.loads(args.preimage.read_text(encoding="utf-8")),
                {
                    "url": args.url, "title": args.title, "mainline": args.mainline, "date": args.date,
                    "recent_summary": args.recent_summary, "mainline_summary": args.mainline_summary,
                    "placement": args.placement,
                },
            )
            args.out_dir.mkdir(parents=True, exist_ok=True)
            dump = lambda name, value: (args.out_dir / name).write_text(  # noqa: E731
                json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            dump("index-update-ops.json", built["ops"])
            dump("index-expected-body.json", built["expected_body"])
            dump("index-change-plan.json", built["plan"])
            (args.out_dir / "index-expected.md").write_text(built["expected_markdown"], encoding="utf-8")
            summary = {key: built["plan"][key] for key in ("base_version", "recent_updates", "article_count", "log_entries", "blocks")}
            print(json.dumps({"ok": True, "ops": len(built["ops"]), **summary}, ensure_ascii=False, indent=2))
            return 0
        result = verify(
            json.loads(args.preimage.read_text(encoding="utf-8")),
            json.loads(args.postimage.read_text(encoding="utf-8")),
            json.loads((args.work_dir / "index-expected-body.json").read_text(encoding="utf-8")),
            json.loads((args.work_dir / "index-change-plan.json").read_text(encoding="utf-8")),
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["ok"] else 1
    except (PlanError, OSError, KeyError, StopIteration, json.JSONDecodeError) as error:
        message = str(error) if isinstance(error, PlanError) else "index sync input is invalid or unreadable"
        print(json.dumps({"ok": False, "error": message}, ensure_ascii=False, indent=2))
        return 1


if __name__ == "__main__":
    sys.exit(main())
