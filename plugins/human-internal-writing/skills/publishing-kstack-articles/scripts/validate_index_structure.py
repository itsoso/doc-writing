#!/usr/bin/env python3
"""Capture and compare representation-independent index/hub structure."""

from __future__ import annotations

import argparse
import datetime
import hashlib
import html
from html.parser import HTMLParser
import json
import posixpath
import re
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlsplit, urlunsplit


SCRIPT_PATH = Path(__file__).resolve()
MANIFEST_PATH = SCRIPT_PATH.parents[3] / ".codex-plugin" / "plugin.json"
STYLE_VALIDATOR_PATH = SCRIPT_PATH.with_name("validate_docs_style.py")
SCHEMA_VERSION = "kstack.index-structure.v1"

ATX_HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$", re.MULTILINE)
MARKDOWN_IMAGE_RE = re.compile(
    r"!\[([^\]]*)\]\(\s*(?:<([^>]+)>|([^\s)]+))(?:\s+['\"][^'\"]*['\"])?\s*\)"
)
MARKDOWN_LINK_RE = re.compile(
    r"(?<!!)\[([^\]]+)\]\(\s*(?:<([^>]+)>|([^\s)]+))(?:\s+['\"][^'\"]*['\"])?\s*\)"
)
HTML_HEADING_RE = re.compile(r"<h[1-6]\b", re.IGNORECASE)
INLINE_LINK_RE = re.compile(r"!?\[([^\]]+)\]\([^)]*\)")
INLINE_TAG_RE = re.compile(r"<[^>]+>")

# Recent-updates section of an article index. The section holds one block form only:
# a single-level list, newest first, one item per article.
RECENT_UPDATES_HEADING = "最近更新"
RECENT_UPDATES_FORM = "主线 NN｜[主标题](文章 URL) — YYYY.MM.DD · 一句话进展"
RECENT_UPDATES_SCHEMA_VERSION = "kstack.index-recent-updates-validation.v1"
RECENT_ENTRY_RE = re.compile(
    r"^主线 (?P<mainline>\d{2}(?: · \d{2})*)｜\s*\x00(?P<link>\d+)\x00\s*—\s*"
    r"(?P<date>\d{4}\.\d{2}\.\d{2}) · (?P<summary>\S.*)$"
)
RECENT_UPDATES_MAX_ENTRIES = 8
# Entries under a mainline heading (`NN｜…`). Order there is editorial reading order, so only
# the form is checked.
MAINLINE_HEADING_RE = re.compile(r"^\d{2}｜")
MAINLINE_ENTRY_FORM = "[主标题](文章 URL) — YYYY.MM.DD · 一句话说明"
MAINLINE_ENTRIES_SCHEMA_VERSION = "kstack.index-mainline-entries-validation.v1"
MAINLINE_ENTRY_RE = re.compile(
    r"^\x000\x00\s*—\s*(?P<date>\d{4}\.\d{2}\.\d{2}) · (?P<summary>\S.*)$"
)
ORPHAN_NOTE_RE = re.compile(r"^(?:\d{4}\.)?\d{2}\.\d{2} · ")
LIST_ITEM_RE = re.compile(r"^\s{0,3}[-*+]\s+(.*)$")
THEMATIC_BREAK_RE = re.compile(r"^(?:-{3,}|\*{3,}|_{3,})$")
HTML_HEADING_BLOCK_RE = re.compile(r"<h([1-6])\b[^>]*>(.*?)</h\1\s*>", re.IGNORECASE | re.DOTALL)
HTML_ANCHOR_RE = re.compile(
    r"<a\b[^>]*?\bhref\s*=\s*(['\"])(.*?)\1[^>]*>(.*?)</a\s*>", re.IGNORECASE | re.DOTALL
)
HTML_IMAGE_RE = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
HTML_LIST_ITEM_RE = re.compile(r"<li\b[^>]*>(.*?)</li\s*>", re.IGNORECASE | re.DOTALL)
HTML_LIST_ROLE_PARAGRAPH_RE = re.compile(
    r"<p\b(?=[^>]*\bdata-kstack-role\s*=\s*['\"]list['\"])[^>]*>(.*?)</p\s*>",
    re.IGNORECASE | re.DOTALL,
)
HTML_PARAGRAPH_RE = re.compile(r"<p\b[^>]*>(.*?)</p\s*>", re.IGNORECASE | re.DOTALL)
HTML_RULE_RE = re.compile(r"<hr\b[^>]*>", re.IGNORECASE)
HTML_ATTRIBUTE_RE = r"\b{name}\s*=\s*(['\"])(.*?)\1"


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _file_sha256(path: Path) -> str:
    return _sha256(path.read_bytes())


def _plugin_version() -> str:
    return str(json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))["version"])


def _normalize_text(value: str) -> str:
    value = html.unescape(value)
    value = INLINE_LINK_RE.sub(lambda match: match.group(1), value)
    value = INLINE_TAG_RE.sub("", value)
    value = re.sub(r"(?<!\\)[*_~`]", "", value)
    return re.sub(r"\s+", " ", value).strip()


def _canonical_target(value: str) -> str:
    value = html.unescape(value.strip().strip("<>"))
    parts = urlsplit(value)
    scheme = parts.scheme.lower()
    netloc = parts.netloc.lower()
    if scheme == "http" and netloc.endswith(":80"):
        netloc = netloc[:-3]
    elif scheme == "https" and netloc.endswith(":443"):
        netloc = netloc[:-4]

    path = parts.path
    if path:
        normalized = posixpath.normpath(path)
        if path.endswith("/") and normalized != "/":
            normalized += "/"
        path = normalized
    if scheme in {"http", "https"} and not path:
        path = "/"
    return urlunsplit((scheme, netloc, path, parts.query, parts.fragment))


class _SemanticHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.headings: list[dict[str, object]] = []
        self.links: list[dict[str, str]] = []
        self.images: list[dict[str, str]] = []
        self._heading_level: int | None = None
        self._heading_parts: list[str] = []
        self._link_target: str | None = None
        self._link_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        attributes = {name.lower(): value or "" for name, value in attrs}
        if re.fullmatch(r"h[1-6]", tag):
            self._heading_level = int(tag[1])
            self._heading_parts = []
        elif tag == "a" and attributes.get("href"):
            self._link_target = _canonical_target(attributes["href"])
            self._link_parts = []
        elif tag == "img" and attributes.get("src"):
            self.images.append(
                {
                    "alt": _normalize_text(attributes.get("alt", "")),
                    "target": _canonical_target(attributes["src"]),
                }
            )

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)

    def handle_data(self, data: str) -> None:
        if self._heading_level is not None:
            self._heading_parts.append(data)
        if self._link_target is not None:
            self._link_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if self._heading_level is not None and tag == f"h{self._heading_level}":
            self.headings.append(
                {
                    "level": self._heading_level,
                    "text": _normalize_text("".join(self._heading_parts)),
                }
            )
            self._heading_level = None
            self._heading_parts = []
        elif tag == "a" and self._link_target is not None:
            self.links.append(
                {
                    "text": _normalize_text("".join(self._link_parts)),
                    "target": self._link_target,
                }
            )
            self._link_target = None
            self._link_parts = []


def _flat(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _markdownish(source: str) -> str:
    """Rewrite block-level HTML as Markdown so mixed Docs readbacks parse one way.

    `word +fetch --format raw` returns an HTML masthead followed by Markdown
    headings, links and list items. Styled Docs sources are HTML throughout.
    """

    def anchor(match: re.Match[str]) -> str:
        return f"[{_flat(INLINE_TAG_RE.sub('', match.group(3)))}]({match.group(2).strip()})"

    def image(match: re.Match[str]) -> str:
        tag = match.group(0)
        src = re.search(HTML_ATTRIBUTE_RE.format(name="src"), tag, re.IGNORECASE | re.DOTALL)
        alt = re.search(HTML_ATTRIBUTE_RE.format(name="alt"), tag, re.IGNORECASE | re.DOTALL)
        if not src:
            return ""
        return f"![{_flat(alt.group(2)) if alt else ''}]({src.group(2).strip()})"

    def heading(match: re.Match[str]) -> str:
        return f"\n\n{'#' * int(match.group(1))} {_flat(INLINE_TAG_RE.sub('', match.group(2)))}\n\n"

    text = HTML_ANCHOR_RE.sub(anchor, source)
    text = HTML_IMAGE_RE.sub(image, text)
    text = HTML_HEADING_BLOCK_RE.sub(heading, text)
    text = HTML_RULE_RE.sub("\n\n---\n\n", text)
    text = HTML_LIST_ITEM_RE.sub(lambda match: f"\n- {_flat(match.group(1))}\n", text)
    text = HTML_LIST_ROLE_PARAGRAPH_RE.sub(lambda match: f"\n- {_flat(match.group(1))}\n", text)
    return HTML_PARAGRAPH_RE.sub(lambda match: f"\n\n{_flat(match.group(1))}\n\n", text)


def _recent_updates_blocks(source: str) -> list[dict[str, str]] | None:
    """Return the blocks between the recent-updates heading and the next heading or rule."""

    lines = _markdownish(source).splitlines()
    start: int | None = None
    for index, line in enumerate(lines):
        match = ATX_HEADING_RE.match(line)
        if match and _normalize_text(match.group(2)) == RECENT_UPDATES_HEADING:
            start = index + 1
            break
    if start is None:
        return None

    blocks: list[dict[str, str]] = []
    paragraph: list[str] = []

    def flush() -> None:
        if paragraph:
            blocks.append({"kind": "paragraph", "raw": " ".join(paragraph)})
            paragraph.clear()

    for line in lines[start:]:
        stripped = line.strip()
        if ATX_HEADING_RE.match(line) or THEMATIC_BREAK_RE.match(stripped):
            break
        if not INLINE_TAG_RE.sub("", stripped).strip():
            flush()
            continue
        item = LIST_ITEM_RE.match(line)
        if item:
            flush()
            blocks.append({"kind": "list", "raw": item.group(1)})
        else:
            paragraph.append(stripped)
    flush()
    return blocks


def _parse_recent_entry(raw: str) -> dict[str, str] | None:
    links: list[tuple[str, str]] = []

    def stash(match: re.Match[str]) -> str:
        links.append((match.group(1), match.group(2) or match.group(3)))
        return f"\x00{len(links) - 1}\x00"

    body = MARKDOWN_LINK_RE.sub(stash, raw)
    if len(links) != 1 or MARKDOWN_IMAGE_RE.search(body):
        return None
    plain = _flat(html.unescape(INLINE_TAG_RE.sub("", body)).replace("**", ""))
    match = RECENT_ENTRY_RE.match(plain)
    title = _normalize_text(links[0][0])
    if not match or not title:
        return None
    try:
        datetime.date(*(int(part) for part in match.group("date").split(".")))
    except ValueError:
        return None
    return {
        "mainline": match.group("mainline"),
        "title": title,
        "target": _canonical_target(links[0][1]),
        "date": match.group("date"),
        "summary": match.group("summary"),
    }


def _recent_updates_structure(source: str) -> list[dict[str, object]] | None:
    blocks = _recent_updates_blocks(source)
    if blocks is None:
        return None
    entries: list[dict[str, object]] = []
    for block in blocks:
        parsed = _parse_recent_entry(block["raw"]) if block["kind"] == "list" else None
        entries.append(parsed if parsed else {"malformed": True, "kind": block["kind"]})
    return entries


def _stash_links(raw: str) -> tuple[str, list[tuple[str, str]]]:
    links: list[tuple[str, str]] = []

    def stash(match: re.Match[str]) -> str:
        links.append((match.group(1), match.group(2) or match.group(3)))
        return f"\x00{len(links) - 1}\x00"

    body = MARKDOWN_LINK_RE.sub(stash, raw)
    return _flat(html.unescape(INLINE_TAG_RE.sub("", body)).replace("**", "")), links


def _valid_date(value: str) -> bool:
    try:
        datetime.date(*(int(part) for part in value.split(".")))
    except ValueError:
        return False
    return True


def check_mainline_entries(raw_source: bytes) -> dict[str, object]:
    """Check that every article entry under a mainline heading is a list item in one form.

    A paragraph that is only a title link, or a paragraph that opens with a date, is the
    two-paragraph entry this rule retires. Other paragraphs (section intro, status, reading
    order, version notes) are left alone. Findings never quote content.
    """

    findings: list[dict[str, str]] = []
    lines = _markdownish(raw_source.decode("utf-8")).splitlines()
    section: int | None = None
    sections = 0
    entries = 0
    position = 0
    for line in lines:
        stripped = line.strip()
        heading = ATX_HEADING_RE.match(line)
        if heading:
            if MAINLINE_HEADING_RE.match(_normalize_text(heading.group(2))):
                sections += 1
                section, position = sections, 0
            else:
                section = None
            continue
        if THEMATIC_BREAK_RE.match(stripped):
            section = None
            continue
        if section is None or not INLINE_TAG_RE.sub("", stripped).strip():
            continue
        position += 1
        item = LIST_ITEM_RE.match(line)
        plain, links = _stash_links(item.group(1) if item else stripped)
        where = f"Block {position} under mainline section {section}"
        if item:
            if not links:
                continue
            entries += 1
            match = MAINLINE_ENTRY_RE.match(plain)
            if len(links) != 1 or not match or not _valid_date(match.group("date")):
                findings.append(
                    {
                        "code": "mainline_entry_form",
                        "message": f"{where} is a list item outside the required form "
                        f"`{MAINLINE_ENTRY_FORM}`.",
                    }
                )
        elif re.fullmatch(r"\x000\x00", plain) or ORPHAN_NOTE_RE.match(plain):
            findings.append(
                {
                    "code": "mainline_entry_non_list_block",
                    "message": f"{where} is a standalone title or dated note paragraph; "
                    "mainline entries are single list items.",
                }
            )
    return {"section_count": sections, "entry_count": entries, "findings": findings}


def check_recent_updates(
    raw_source: bytes,
    *,
    expect: dict[str, str] | None = None,
    required: bool = False,
    max_entries: int | None = RECENT_UPDATES_MAX_ENTRIES,
) -> dict[str, object]:
    """Check that the recent-updates section is one newest-first list in the required form.

    Findings never quote titles, link targets or summaries, so the result can be
    kept in a redacted evidence projection.
    """

    findings: list[dict[str, str]] = []

    def add(code: str, message: str) -> None:
        findings.append({"code": code, "message": message})

    entries = _recent_updates_structure(raw_source.decode("utf-8"))
    if entries is None:
        if required or expect:
            add(
                "recent_updates_section_missing",
                f"No `{RECENT_UPDATES_HEADING}` heading was found in the index.",
            )
        return {"present": False, "entry_count": 0, "findings": findings}

    well_formed: list[dict[str, str]] = []
    for position, entry in enumerate(entries, start=1):
        if entry.get("malformed"):
            if entry.get("kind") == "list":
                add(
                    "recent_updates_entry_form",
                    f"Block {position} of the recent-updates section is a list item outside "
                    f"the required form `{RECENT_UPDATES_FORM}`.",
                )
            else:
                add(
                    "recent_updates_non_list_block",
                    f"Block {position} of the recent-updates section is not a list item; "
                    "standalone title or note paragraphs are not an accepted entry form.",
                )
        else:
            well_formed.append(entry)  # type: ignore[arg-type]

    if not entries:
        add("recent_updates_empty", "The recent-updates section has no entries.")
    if max_entries is not None and len(entries) > max_entries:
        add(
            "recent_updates_over_limit",
            f"The recent-updates section has {len(entries)} blocks; it keeps at most "
            f"{max_entries} entries, and older articles stay under their mainline only.",
        )
    for position in range(1, len(well_formed)):
        if well_formed[position]["date"] > well_formed[position - 1]["date"]:
            add(
                "recent_updates_order",
                "Recent-update entries are not ordered newest first: "
                f"well-formed entry {position + 1} is dated later than entry {position}.",
            )
    targets = [entry["target"] for entry in well_formed]
    if len(set(targets)) != len(targets):
        add(
            "recent_updates_duplicate_target",
            "The same article is listed more than once in the recent-updates section.",
        )

    if expect:
        wanted = _canonical_target(expect["url"])
        matches = [entry for entry in well_formed if entry["target"] == wanted]
        if not matches:
            add(
                "recent_updates_expected_entry_missing",
                "The expected article is not present as a well-formed recent-update entry.",
            )
        else:
            entry = matches[0]
            for field in ("title", "mainline", "date"):
                value = expect.get(field)
                if value is None:
                    continue
                expected_value = _normalize_text(value) if field == "title" else value.strip()
                if entry[field] != expected_value:
                    add(
                        "recent_updates_expected_entry_mismatch",
                        f"The expected article's recent-update entry has a different {field}.",
                    )
    return {"present": True, "entry_count": len(entries), "findings": findings}


def _markdown_structure(source: str) -> dict[str, object]:
    headings = [
        {"level": len(match.group(1)), "text": _normalize_text(match.group(2))}
        for match in ATX_HEADING_RE.finditer(source)
    ]
    links = [
        {
            "text": _normalize_text(match.group(1)),
            "target": _canonical_target(match.group(2) or match.group(3)),
        }
        for match in MARKDOWN_LINK_RE.finditer(source)
    ]
    images = [
        {
            "alt": _normalize_text(match.group(1)),
            "target": _canonical_target(match.group(2) or match.group(3)),
        }
        for match in MARKDOWN_IMAGE_RE.finditer(source)
    ]
    return _normalized_structure(headings, links, images)


def _html_structure(source: str) -> dict[str, object]:
    parser = _SemanticHTMLParser()
    parser.feed(source)
    parser.close()
    return _normalized_structure(parser.headings, parser.links, parser.images)


def _normalized_structure(
    headings: list[dict[str, object]],
    links: list[dict[str, str]],
    images: list[dict[str, str]],
) -> dict[str, object]:
    canonical_links = sorted(
        ({"text": item["text"], "target": item["target"]} for item in links),
        key=lambda item: (item["target"], item["text"]),
    )
    unique_links: list[dict[str, str]] = []
    seen_links: set[tuple[str, str]] = set()
    for item in canonical_links:
        key = (item["text"], item["target"])
        if key not in seen_links:
            unique_links.append(item)
            seen_links.add(key)
    ordered_image_keys = [
        {"key": item["alt"] or PurePosixPath(urlsplit(item["target"]).path).name}
        for item in images
    ]
    return {
        "headings": headings,
        "links": unique_links,
        "image_count": len(images),
        "images": ordered_image_keys,
    }


def extract_structure(raw_source: bytes, format_hint: str = "auto") -> dict[str, object]:
    source = raw_source.decode("utf-8")
    selected = format_hint
    if selected == "auto":
        has_html_heading = bool(HTML_HEADING_RE.search(source))
        has_markdown = bool(
            ATX_HEADING_RE.search(source)
            or MARKDOWN_LINK_RE.search(source)
            or MARKDOWN_IMAGE_RE.search(source)
        )
        if has_html_heading and has_markdown:
            # A raw Docs readback: HTML masthead followed by Markdown blocks.
            selected = "mixed"
        else:
            selected = "html" if has_html_heading else "markdown"
    if selected == "html":
        structure = _html_structure(source)
    elif selected == "markdown":
        structure = _markdown_structure(source)
    elif selected == "mixed":
        structure = _markdown_structure(_markdownish(source))
    else:
        raise ValueError(f"unsupported structure format: {format_hint}")
    recent_updates = _recent_updates_structure(source)
    if recent_updates is not None:
        structure["recent_updates"] = recent_updates
    return structure


def capture_contract(
    raw_source: bytes,
    *,
    format_hint: str = "auto",
    source_name: str | None = None,
) -> dict[str, object]:
    contract: dict[str, object] = {
        "schema_version": SCHEMA_VERSION,
        "plugin_version": _plugin_version(),
        "source_sha256": _sha256(raw_source),
        "validator_sha256": _file_sha256(SCRIPT_PATH),
        "style_validator_sha256": _file_sha256(STYLE_VALIDATOR_PATH),
        "structure": extract_structure(raw_source, format_hint),
    }
    if source_name:
        contract["source_path"] = Path(source_name).name
    return contract


def compare_contract(
    raw_source: bytes,
    contract: dict[str, object],
    raw_remote: bytes,
    *,
    source_format: str = "auto",
    remote_format: str = "auto",
) -> dict[str, object]:
    findings: list[dict[str, str]] = []

    def add(code: str, message: str) -> None:
        findings.append({"code": code, "message": message})

    if contract.get("schema_version") != SCHEMA_VERSION or not isinstance(
        contract.get("structure"), dict
    ):
        add("index_contract_invalid", "The index structure contract schema is invalid.")
        expected: dict[str, object] = {}
    else:
        expected = contract["structure"]  # type: ignore[assignment]

    if contract.get("source_sha256") != _sha256(raw_source):
        add(
            "index_source_hash_mismatch",
            "The structure contract is not bound to the current canonical source.",
        )
    if contract.get("plugin_version") != _plugin_version():
        add(
            "index_plugin_version_mismatch",
            "The structure contract was produced by a different plugin version.",
        )
    if contract.get("validator_sha256") != _file_sha256(SCRIPT_PATH):
        add(
            "index_validator_mismatch",
            "The structure contract was produced by a different structure validator.",
        )
    if contract.get("style_validator_sha256") != _file_sha256(STYLE_VALIDATOR_PATH):
        add(
            "index_style_validator_mismatch",
            "The structure contract was produced with a different Docs style validator.",
        )

    local = extract_structure(raw_source, source_format)
    remote = extract_structure(raw_remote, remote_format)
    for field, suffix, description in (
        ("headings", "headings", "heading order"),
        ("links", "links", "canonical link set and targets"),
        ("images", "images", "image count and order"),
    ):
        if expected.get(field) != local.get(field):
            add(
                f"index_local_{suffix}_mismatch",
                f"The current local {description} does not match the structure contract.",
            )
        if expected.get(field) != remote.get(field):
            add(
                f"index_remote_{suffix}_mismatch",
                f"The remote {description} does not match the structure contract.",
            )
    if expected.get("image_count") != local.get("image_count"):
        add(
            "index_local_images_mismatch",
            "The current local image count does not match the structure contract.",
        )
    if expected.get("image_count") != remote.get("image_count"):
        add(
            "index_remote_images_mismatch",
            "The remote image count does not match the structure contract.",
        )

    # Recent-update entries are compared entry for entry, and each side must also
    # satisfy the single list form on its own; a contract captured from a malformed
    # source cannot make a malformed remote pass.
    if expected.get("recent_updates") != local.get("recent_updates"):
        add(
            "index_local_recent_updates_mismatch",
            "The current local recent-update entries do not match the structure contract.",
        )
    if expected.get("recent_updates") != remote.get("recent_updates"):
        add(
            "index_remote_recent_updates_mismatch",
            "The remote recent-update entries do not match the structure contract.",
        )
    for side, raw in (("local", raw_source), ("remote", raw_remote)):
        for finding in check_recent_updates(raw)["findings"]:  # type: ignore[union-attr]
            add(f"index_{side}_{finding['code']}", finding["message"])
        for finding in check_mainline_entries(raw)["findings"]:  # type: ignore[union-attr]
            add(f"index_{side}_{finding['code']}", finding["message"])

    deduplicated: list[dict[str, str]] = []
    seen_codes: set[str] = set()
    for finding in findings:
        if finding["code"] not in seen_codes:
            deduplicated.append(finding)
            seen_codes.add(finding["code"])
    return {
        "schema_version": "kstack.index-structure-validation.v1",
        "source_sha256": _sha256(raw_source),
        "remote_sha256": _sha256(raw_remote),
        "ok": not deduplicated,
        "finding_count": len(deduplicated),
        "findings": deduplicated,
    }


def _emit(payload: dict[str, object], *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    elif payload.get("ok", True):
        print("Index structure validation: PASS")
    else:
        for finding in payload.get("findings", []):
            print(f"{finding['code']}: {finding['message']}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Capture or compare a maintained index/hub structure contract."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    capture = subparsers.add_parser("capture")
    capture.add_argument("--source", required=True, type=Path)
    capture.add_argument("--output", required=True, type=Path)
    capture.add_argument("--format", choices=("auto", "markdown", "html"), default="auto")
    capture.add_argument("--json", action="store_true")

    compare = subparsers.add_parser("compare")
    compare.add_argument("--source", required=True, type=Path)
    compare.add_argument("--contract", required=True, type=Path)
    compare.add_argument("--remote", required=True, type=Path)
    compare.add_argument("--source-format", choices=("auto", "markdown", "html"), default="auto")
    compare.add_argument("--remote-format", choices=("auto", "markdown", "html"), default="auto")
    compare.add_argument("--json", action="store_true")

    recent = subparsers.add_parser(
        "recent-updates",
        help=f"check that `## {RECENT_UPDATES_HEADING}` is one newest-first list in the required form",
    )
    recent.add_argument("--source", required=True, type=Path)
    recent.add_argument("--expect-url")
    recent.add_argument("--expect-title")
    recent.add_argument("--expect-mainline")
    recent.add_argument("--expect-date")
    recent.add_argument("--max-entries", type=int, default=RECENT_UPDATES_MAX_ENTRIES)
    recent.add_argument("--json", action="store_true")

    mainline = subparsers.add_parser(
        "mainline-entries",
        help="check that article entries under every `NN｜` mainline heading are list items in one form",
    )
    mainline.add_argument("--source", required=True, type=Path)
    mainline.add_argument("--json", action="store_true")

    args = parser.parse_args()
    try:
        if args.command == "recent-updates":
            expect: dict[str, str] | None = None
            extras = {
                "title": args.expect_title,
                "mainline": args.expect_mainline,
                "date": args.expect_date,
            }
            if args.expect_url:
                expect = {"url": args.expect_url}
                expect.update({key: value for key, value in extras.items() if value is not None})
            elif any(value is not None for value in extras.values()):
                raise ValueError("--expect-title/--expect-mainline/--expect-date need --expect-url")
            raw_source = args.source.read_bytes()
            checked = check_recent_updates(
                raw_source, expect=expect, required=True, max_entries=args.max_entries
            )
            findings = checked["findings"]
            result = {
                "ok": not findings,
                "schema_version": RECENT_UPDATES_SCHEMA_VERSION,
                "required_form": RECENT_UPDATES_FORM,
                "entry_count": checked["entry_count"],
                "expected_entry_checked": expect is not None,
                "finding_count": len(findings),  # type: ignore[arg-type]
                "findings": findings,
                "source_path": args.source.name,
                "source_sha256": _sha256(raw_source),
                "validator_sha256": _file_sha256(SCRIPT_PATH),
                "plugin_version": _plugin_version(),
            }
        elif args.command == "mainline-entries":
            raw_source = args.source.read_bytes()
            checked = check_mainline_entries(raw_source)
            findings = checked["findings"]
            result = {
                "ok": not findings,
                "schema_version": MAINLINE_ENTRIES_SCHEMA_VERSION,
                "required_form": MAINLINE_ENTRY_FORM,
                "section_count": checked["section_count"],
                "entry_count": checked["entry_count"],
                "finding_count": len(findings),  # type: ignore[arg-type]
                "findings": findings,
                "source_path": args.source.name,
                "source_sha256": _sha256(raw_source),
                "validator_sha256": _file_sha256(SCRIPT_PATH),
                "plugin_version": _plugin_version(),
            }
        elif args.command == "capture":
            contract = capture_contract(
                args.source.read_bytes(),
                format_hint=args.format,
                source_name=args.source.name,
            )
            args.output.write_text(
                json.dumps(contract, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            result = {
                "ok": True,
                "schema_version": contract["schema_version"],
                "source_path": args.source.name,
                "contract_path": args.output.name,
                "source_sha256": contract["source_sha256"],
            }
        else:
            contract = json.loads(args.contract.read_text(encoding="utf-8"))
            result = compare_contract(
                args.source.read_bytes(),
                contract,
                args.remote.read_bytes(),
                source_format=args.source_format,
                remote_format=args.remote_format,
            )
            result["source_path"] = args.source.name
            result["contract_path"] = args.contract.name
            result["remote_path"] = args.remote.name
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError, ValueError):
        result = {
            "ok": False,
            "schema_version": "kstack.index-structure-validation.v1",
            "finding_count": 1,
            "findings": [
                {
                    "code": "index_input_invalid",
                    "message": "Index structure input is invalid or unreadable.",
                }
            ],
        }

    _emit(result, as_json=args.json)
    return 0 if result.get("ok") is True else 1


if __name__ == "__main__":
    raise SystemExit(main())
