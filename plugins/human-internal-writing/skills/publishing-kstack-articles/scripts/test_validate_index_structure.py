from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).with_name("validate_index_structure.py")
SPEC = importlib.util.spec_from_file_location("validate_index_structure", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


SOURCE = """# 示例知识入口

## 全局介绍

这些主线共同构成一个反馈系统。

## 01｜主线甲

- [进入甲](https://example.com/a) — 2026.01.01 · 说明甲。

![甲图](images/a.png)

## 02｜主线乙

- [进入乙](https://example.com/b) — 2026.01.02 · 说明乙。

![乙图](images/b.png)
"""


class IndexStructureContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.contract = MODULE.capture_contract(SOURCE.encode("utf-8"))

    def codes(self, remote: str, *, source: str = SOURCE) -> set[str]:
        result = MODULE.compare_contract(
            source.encode("utf-8"),
            self.contract,
            remote.encode("utf-8"),
        )
        return {finding["code"] for finding in result["findings"]}

    def test_matching_exported_markdown_passes(self) -> None:
        result = MODULE.compare_contract(
            SOURCE.encode("utf-8"),
            self.contract,
            SOURCE.encode("utf-8"),
        )

        self.assertTrue(result["ok"])
        self.assertEqual([], result["findings"])

    def test_contract_binds_source_plugin_and_validator_versions(self) -> None:
        self.assertEqual("kstack.index-structure.v1", self.contract["schema_version"])
        self.assertEqual(64, len(self.contract["source_sha256"]))
        self.assertEqual(64, len(self.contract["validator_sha256"]))
        self.assertEqual(64, len(self.contract["style_validator_sha256"]))
        self.assertRegex(self.contract["plugin_version"], r"^\d+\.\d+\.\d+$")
        self.assertEqual(2, self.contract["structure"]["image_count"])

    def test_changed_heading_order_is_rejected(self) -> None:
        remote = SOURCE.replace("## 01｜主线甲", "## __SWAP__", 1).replace(
            "## 02｜主线乙",
            "## 01｜主线甲",
            1,
        ).replace("## __SWAP__", "## 02｜主线乙", 1)
        self.assertIn("index_remote_headings_mismatch", self.codes(remote))

    def test_changed_link_target_is_rejected(self) -> None:
        remote = SOURCE.replace("https://example.com/b", "https://example.com/changed")
        self.assertIn("index_remote_links_mismatch", self.codes(remote))

    def test_changed_image_order_is_rejected(self) -> None:
        remote = SOURCE.replace("![甲图](images/a.png)", "![占位](images/swap.png)", 1).replace(
            "![乙图](images/b.png)",
            "![甲图](images/a.png)",
            1,
        ).replace("![占位](images/swap.png)", "![乙图](images/b.png)", 1)
        self.assertIn("index_remote_images_mismatch", self.codes(remote))

    def test_changed_image_count_is_rejected(self) -> None:
        remote = SOURCE.replace("\n![乙图](images/b.png)\n", "\n")
        self.assertIn("index_remote_images_mismatch", self.codes(remote))

    def test_changed_local_source_cannot_reuse_the_contract(self) -> None:
        changed = SOURCE.replace("这些主线共同构成一个反馈系统。", "本地源已经改变。")
        self.assertIn(
            "index_source_hash_mismatch",
            self.codes(SOURCE, source=changed),
        )

    def test_html_readback_compares_by_semantics_not_markup(self) -> None:
        remote = """
        <h1><span>示例知识入口</span></h1>
        <h2>全局介绍</h2>
        <h2>01｜主线甲</h2>
        <ul><li><a href="https://example.com/a">进入甲</a> — 2026.01.01 · 说明甲。</li></ul>
        <p><img src="images/a.png" alt="甲图"></p>
        <h2>02｜主线乙</h2>
        <ul><li><a href="https://example.com/b">进入乙</a> — 2026.01.02 · 说明乙。</li></ul>
        <p><img src="images/b.png" alt="乙图"></p>
        """
        result = MODULE.compare_contract(
            SOURCE.encode("utf-8"),
            self.contract,
            remote.encode("utf-8"),
        )
        self.assertTrue(result["ok"], result)

    def test_cli_capture_and_compare_avoid_absolute_paths(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = root / "index.md"
            remote = root / "remote.md"
            contract = root / "index-structure.json"
            source.write_text(SOURCE, encoding="utf-8")
            remote.write_text(SOURCE, encoding="utf-8")

            captured = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "capture",
                    "--source",
                    str(source),
                    "--output",
                    str(contract),
                    "--json",
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            compared = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "compare",
                    "--source",
                    str(source),
                    "--contract",
                    str(contract),
                    "--remote",
                    str(remote),
                    "--json",
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            saved = json.loads(contract.read_text(encoding="utf-8"))

        self.assertEqual(0, captured.returncode, captured.stderr or captured.stdout)
        self.assertEqual(0, compared.returncode, compared.stderr or compared.stdout)
        self.assertNotIn(temp_dir, captured.stdout)
        self.assertNotIn(temp_dir, compared.stdout)
        self.assertEqual("index.md", saved["source_path"])


NEW_ENTRY = (
    '- <span style="color:#202124;">主线 02｜</span>[新文章](https://example.com/new)'
    '<span style="color:#202124;"> — 2026.11.11 · 讨论稿摘要。</span>'
)
OLD_ENTRY = (
    '- <span style="color:#202124;">主线 06｜</span>[旧文章](https://example.com/old)'
    '<span style="color:#202124;"> — 2026.11.09 · 旧摘要。</span>'
)
# Shaped like a raw Docs readback: HTML masthead, then Markdown blocks.
INDEX = f"""<h1 align="center"><span style="color:#17344b;">示例索引</span></h1>

## <span style="color:#2e74b5;">最近更新</span>

{NEW_ENTRY}
{OLD_ENTRY}

---

按主线浏览。

## <span style="color:#2e74b5;">02｜主线乙</span>

<span style="color:#2e74b5;">继续阅读</span>

- [新文章](https://example.com/new)<span style="color:#202124;"> — 2026.11.11 · 讨论稿：主线条目也是列表项。</span>
"""
MAINLINE_ITEM = '- [新文章](https://example.com/new)<span style="color:#202124;"> — 2026.11.11 · 讨论稿：主线条目也是列表项。</span>'
HERO_PAIR = (
    "[抢先的文章](https://example.com/hero)\n\n"
    '<span style="color:#5f6368;">2026.11.12 · 主线 02｜两段式说明。</span>\n\n'
)


class RecentUpdatesFormTests(unittest.TestCase):
    def codes(self, source: str, **kwargs: object) -> list[str]:
        result = MODULE.check_recent_updates(source.encode("utf-8"), **kwargs)
        return [finding["code"] for finding in result["findings"]]

    def test_single_newest_first_list_passes(self) -> None:
        result = MODULE.check_recent_updates(INDEX.encode("utf-8"), required=True)

        self.assertTrue(result["present"])
        self.assertEqual(2, result["entry_count"])
        self.assertEqual([], result["findings"])

    def test_title_plus_note_paragraph_pair_is_rejected(self) -> None:
        stacked = INDEX.replace(NEW_ENTRY, HERO_PAIR + NEW_ENTRY, 1)

        self.assertEqual(
            ["recent_updates_non_list_block", "recent_updates_non_list_block"],
            self.codes(stacked),
        )

    def test_list_items_outside_the_form_are_rejected(self) -> None:
        variants = {
            "no date": NEW_ENTRY.replace(" — 2026.11.11 · ", " — "),
            "short date": NEW_ENTRY.replace("2026.11.11", "11.11"),
            "no dash": NEW_ENTRY.replace(" — 2026.11.11", " 2026.11.11"),
            "no mainline": NEW_ENTRY.replace("主线 02｜", ""),
            "no link": NEW_ENTRY.replace("[新文章](https://example.com/new)", "新文章"),
            "date in link": NEW_ENTRY.replace("[新文章]", "[新文章](https://example.com/x) [2026.11.11]"),
            "impossible date": NEW_ENTRY.replace("2026.11.11", "2026.13.40"),
        }
        for name, entry in variants.items():
            with self.subTest(name=name):
                self.assertIn(
                    "recent_updates_entry_form",
                    self.codes(INDEX.replace(NEW_ENTRY, entry, 1)),
                )

    def test_entries_must_be_newest_first_and_unique(self) -> None:
        swapped = INDEX.replace(NEW_ENTRY + "\n" + OLD_ENTRY, OLD_ENTRY + "\n" + NEW_ENTRY, 1)
        duplicated = INDEX.replace(OLD_ENTRY, NEW_ENTRY, 1)

        self.assertEqual(["recent_updates_order"], self.codes(swapped))
        self.assertEqual(["recent_updates_duplicate_target"], self.codes(duplicated))

    def test_recent_updates_keeps_at_most_the_configured_number_of_entries(self) -> None:
        extra = "\n".join(
            OLD_ENTRY.replace("example.com/old", f"example.com/old{n}") for n in range(8)
        )
        crowded = INDEX.replace(OLD_ENTRY, OLD_ENTRY + "\n" + extra, 1)

        self.assertEqual(["recent_updates_over_limit"], self.codes(crowded))
        self.assertEqual([], self.codes(crowded, max_entries=None))
        self.assertEqual(8, MODULE.RECENT_UPDATES_MAX_ENTRIES)

    def test_mainline_entries_are_single_list_items(self) -> None:
        def mainline_codes(source: str) -> list[str]:
            result = MODULE.check_mainline_entries(source.encode("utf-8"))
            return [finding["code"] for finding in result["findings"]]

        good = MODULE.check_mainline_entries(INDEX.encode("utf-8"))
        self.assertEqual((1, 1, []), (good["section_count"], good["entry_count"], good["findings"]))
        pair = (
            "[新文章](https://example.com/new)\n\n"
            '<span style="color:#5f6368;">2026.11.11 · 讨论稿 — 两段式。</span>'
        )
        self.assertEqual(
            ["mainline_entry_non_list_block", "mainline_entry_non_list_block"],
            mainline_codes(INDEX.replace(MAINLINE_ITEM, pair)),
        )
        self.assertEqual(
            ["mainline_entry_form"],
            mainline_codes(INDEX.replace(" — 2026.11.11 · 讨论稿：主线", " — 11.11 · 讨论稿：主线")),
        )
        # Notes that are not entries stay paragraphs: labels, reading order, version notes.
        notes = INDEX + "\n阅读顺序｜甲 → 乙\n\n版本记录｜[旧版](https://example.com/v1)；历史正文保留。\n"
        self.assertEqual([], mainline_codes(notes))
        # The recent-updates list above the rule is not judged by the mainline form.
        self.assertEqual([], mainline_codes(INDEX))

    def test_compare_blocks_a_malformed_mainline_entry_on_either_side(self) -> None:
        raw = INDEX.encode("utf-8")
        contract = MODULE.capture_contract(raw)
        remote = INDEX.replace(MAINLINE_ITEM, "[新文章](https://example.com/new)")
        result = MODULE.compare_contract(raw, contract, remote.encode("utf-8"))

        self.assertEqual(
            {"index_remote_mainline_entry_non_list_block"},
            {finding["code"] for finding in result["findings"]},
        )

    def test_missing_section_is_a_finding_only_when_required(self) -> None:
        self.assertEqual([], self.codes(SOURCE))
        self.assertEqual(["recent_updates_section_missing"], self.codes(SOURCE, required=True))

    def test_expected_article_must_be_present_with_matching_fields(self) -> None:
        expect = {
            "url": "https://example.com/new",
            "title": "新文章",
            "mainline": "02",
            "date": "2026.11.11",
        }

        self.assertEqual([], self.codes(INDEX, expect=expect))
        self.assertEqual(
            ["recent_updates_expected_entry_mismatch"],
            self.codes(INDEX, expect={**expect, "date": "2026.11.10"}),
        )
        self.assertEqual(
            ["recent_updates_expected_entry_missing"],
            self.codes(INDEX, expect={**expect, "url": "https://example.com/absent"}),
        )
        # An article that exists only as a paragraph pair does not count as present.
        only_pair = INDEX.replace(NEW_ENTRY, HERO_PAIR, 1)
        self.assertIn(
            "recent_updates_expected_entry_missing",
            self.codes(only_pair, expect={"url": "https://example.com/hero"}),
        )

    def test_html_docs_source_list_forms_are_accepted(self) -> None:
        tail = " — 2026.11.11 · 讨论稿摘要。"
        link = '<a href="https://example.com/new">新文章</a>'
        for name, item in {
            "li": f'<ul>\n<li align="left" style="font-size: 11px;">主线 02｜{link}{tail}</li>\n</ul>',
            "role paragraph": f'<p data-kstack-role="list" align="left">主线 02｜{link}{tail}</p>',
        }.items():
            with self.subTest(name=name):
                source = f"<h1>示例索引</h1>\n<h2>最近更新</h2>\n{item}\n<hr>\n<p>按主线浏览。</p>"
                result = MODULE.check_recent_updates(source.encode("utf-8"), required=True)
                self.assertEqual(1, result["entry_count"])
                self.assertEqual([], result["findings"])

    def test_findings_never_quote_titles_targets_or_summaries(self) -> None:
        stacked = INDEX.replace(NEW_ENTRY, HERO_PAIR + NEW_ENTRY.replace("2026.11.11", "11.11"), 1)
        result = MODULE.check_recent_updates(stacked.encode("utf-8"), required=True)
        serialized = json.dumps(result, ensure_ascii=False)

        self.assertTrue(result["findings"])
        for secret in ("新文章", "抢先的文章", "example.com", "两段式说明", "讨论稿摘要"):
            self.assertNotIn(secret, serialized)

    def test_auto_format_reads_a_mixed_docs_readback(self) -> None:
        structure = MODULE.extract_structure(INDEX.encode("utf-8"), "auto")

        self.assertEqual(
            ["示例索引", "最近更新", "02｜主线乙"],
            [heading["text"] for heading in structure["headings"]],
        )
        self.assertEqual(
            {"https://example.com/new", "https://example.com/old"},
            {link["target"] for link in structure["links"]},
        )
        self.assertEqual(
            ["2026.11.11", "2026.11.09"],
            [entry["date"] for entry in structure["recent_updates"]],
        )

    def test_compare_requires_the_remote_list_to_match_entry_for_entry(self) -> None:
        raw = INDEX.encode("utf-8")
        contract = MODULE.capture_contract(raw)

        def compare(remote: str) -> set[str]:
            result = MODULE.compare_contract(raw, contract, remote.encode("utf-8"))
            return {finding["code"] for finding in result["findings"]}

        self.assertEqual(set(), compare(INDEX))
        self.assertEqual(
            {"index_remote_recent_updates_mismatch"},
            compare(INDEX.replace("旧摘要。", "被改写的摘要。")),
        )
        self.assertEqual(
            {
                "index_remote_links_mismatch",
                "index_remote_recent_updates_mismatch",
                "index_remote_recent_updates_non_list_block",
            },
            compare(INDEX.replace(NEW_ENTRY, HERO_PAIR + NEW_ENTRY, 1)),
        )

    def test_a_malformed_source_cannot_certify_a_matching_malformed_remote(self) -> None:
        stacked = INDEX.replace(NEW_ENTRY, HERO_PAIR + NEW_ENTRY, 1).encode("utf-8")
        contract = MODULE.capture_contract(stacked)
        result = MODULE.compare_contract(stacked, contract, stacked)
        codes = {finding["code"] for finding in result["findings"]}

        self.assertFalse(result["ok"])
        self.assertEqual(
            {
                "index_local_recent_updates_non_list_block",
                "index_remote_recent_updates_non_list_block",
            },
            codes,
        )

    def test_cli_recent_updates_reports_without_paths_or_content(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            good = root / "index.md"
            bad = root / "stacked.md"
            good.write_text(INDEX, encoding="utf-8")
            bad.write_text(INDEX.replace(NEW_ENTRY, HERO_PAIR + NEW_ENTRY, 1), encoding="utf-8")

            def run(path: Path, *extra: str) -> subprocess.CompletedProcess[str]:
                return subprocess.run(
                    [sys.executable, str(SCRIPT), "recent-updates", "--source", str(path), "--json", *extra],
                    check=False,
                    capture_output=True,
                    text=True,
                )

            passed = run(
                good,
                "--expect-url", "https://example.com/new",
                "--expect-title", "新文章",
                "--expect-mainline", "02",
                "--expect-date", "2026.11.11",
            )
            failed = run(bad)
            misused = run(good, "--expect-title", "新文章")

        self.assertEqual(0, passed.returncode, passed.stderr or passed.stdout)
        report = json.loads(passed.stdout)
        self.assertTrue(report["ok"])
        self.assertTrue(report["expected_entry_checked"])
        self.assertEqual(2, report["entry_count"])
        self.assertEqual(MODULE.RECENT_UPDATES_FORM, report["required_form"])
        self.assertEqual(1, failed.returncode)
        self.assertIn("recent_updates_non_list_block", failed.stdout)
        self.assertEqual(1, misused.returncode)
        self.assertIn("index_input_invalid", misused.stdout)
        for output in (passed.stdout, failed.stdout):
            self.assertNotIn(temp_dir, output)
            self.assertNotIn("example.com", output)
            self.assertNotIn("新文章", output)


if __name__ == "__main__":
    unittest.main()
