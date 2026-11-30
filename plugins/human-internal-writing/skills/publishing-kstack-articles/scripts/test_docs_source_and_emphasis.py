from __future__ import annotations

import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


BUILDER = _load("build_docs_source")
STYLE = _load("validate_docs_style")
EMPHASIS = _load("check_docs_emphasis")

ARTICLE = """# 示例主标题

副标题补充范围｜讨论稿

2026 年 11 月 11 日

开头一段，结论是：**这一句是重点。** 后面继续。

## 第一节

> 一段引文。

- **要点甲。** 说明甲，见 [来源](https://example.com/a)。
- 要点乙。

![示意图](images/figure.png)

图 1：示意图题注。

## 资料与口径

[1] [来源](https://example.com/a)：说明。

---

材料说明：仅为示例。
"""


def jsonml(first_bold: bool) -> dict:
    opening = (
        [["text", {"color": "#202124"}, "开头一段，结论是："], ["text", {"color": "#202124", "bold": True}, "这一句是重点。"],
         ["text", {"color": "#202124"}, " 后面继续。"]]
        if first_bold
        else [["text", {"color": "#202124"}, "开头一段，结论是：这一句是重点。 后面继续。"]]
    )
    body = [
        "root", {"paper": "A3"},
        ["h1", {"id": "h"}, ["text", {}, "示例主标题"]],
        ["p", {"id": "p1", "lh": 1.45}, *opening],
        ["p", {"id": "l1", "list": {"listId": "x"}}, ["text", {"bold": True}, "要点甲。"], ["text", {}, " 说明甲，见 "],
         ["text", {"link": {"url": "https://example.com/a"}}, "来源"], ["text", {}, "。"]],
    ]
    return {"data": {"result": {"version": 3, "body": body}}}


class DocsSourceBuilderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.source = BUILDER.build(ARTICLE)

    def test_built_source_passes_the_default_style_gate(self) -> None:
        result = STYLE.validation_result(self.source, "default")

        self.assertTrue(result["ok"], result["findings"])
        self.assertEqual("default", result["profile"])

    def test_masthead_roles_links_bold_and_image_survive(self) -> None:
        self.assertIn('data-kstack-role="subtitle"', self.source)
        self.assertIn('data-kstack-role="date"', self.source)
        self.assertIn('data-kstack-role="lead"', self.source)
        self.assertIn('data-kstack-role="caption"', self.source)
        self.assertIn('data-kstack-role="source"', self.source)
        self.assertIn("<strong>这一句是重点。</strong>", self.source)
        self.assertEqual(2, self.source.count('<a href="https://example.com/a">来源</a>'))
        self.assertIn("![示意图](images/figure.png)", self.source)
        self.assertNotIn("font-family", self.source)

    def test_a_masthead_without_the_exact_date_line_is_refused(self) -> None:
        with self.assertRaises(SystemExit):
            BUILDER.build(ARTICLE.replace("2026 年 11 月 11 日", "2026-11-11"))


TABLE = """| 口径 | 日均 | 说明 |
|---|---:|:---|
| 宽口径 | 约 300 万 | 曝光过就算 |
| 点击口径 | 约 100 万 | **只算点击**，见 [口径](https://example.com/b) |
| 写法 | a \\| b | 单元格里的竖线 |"""


def article_with(block: str, after: str = "> 一段引文。") -> str:
    return ARTICLE.replace(after, f"{after}\n\n{block}")


class DocsSourceTableTests(unittest.TestCase):
    def setUp(self) -> None:
        self.source = BUILDER.build(article_with(TABLE))

    def test_a_pipe_table_becomes_one_html_table_and_passes_the_style_gate(self) -> None:
        result = STYLE.validation_result(self.source, "default")

        self.assertTrue(result["ok"], result["findings"])
        self.assertEqual(1, self.source.count("<table>"))
        self.assertEqual(4, self.source.count("<tr>"))
        self.assertEqual(12, self.source.count("<td"))
        self.assertNotIn(">| ", self.source)
        self.assertNotIn("|---", self.source)

    def test_the_header_row_is_bold_on_the_callout_fill_from_the_style_asset(self) -> None:
        fill = BUILDER.STYLE["palette"]["callout"]
        body = BUILDER.style("body")

        self.assertEqual(3, self.source.count(f'<td style="background-color: {fill};">'))
        self.assertIn(f'<p align="left"><strong><span {body}>口径</span></strong></p>', self.source)

    def test_bold_in_a_body_cell_keeps_the_style_on_sibling_spans(self) -> None:
        body = BUILDER.style("body")

        self.assertIn(
            f'<td><p align="left"><strong><span {body}>只算点击</span></strong>'
            f'<span {body}>，见 <a href="https://example.com/b">口径</a></span></p></td>',
            self.source,
        )
        self.assertIn(f'<td><p align="left" {body}>约 100 万</p></td>', self.source)

    def test_an_escaped_pipe_stays_inside_its_cell(self) -> None:
        self.assertIn(">a | b</p></td>", self.source)

    def test_a_table_without_a_separator_row_is_refused(self) -> None:
        with self.assertRaises(SystemExit):
            BUILDER.build(article_with("| 口径 | 日均 |\n| 宽口径 | 约 300 万 |"))

    def test_a_row_with_a_different_cell_count_is_refused(self) -> None:
        with self.assertRaises(SystemExit):
            BUILDER.build(article_with("| 口径 | 日均 |\n|---|---|\n| 宽口径 |"))

    def test_a_table_directly_after_a_list_is_refused(self) -> None:
        with self.assertRaises(SystemExit):
            BUILDER.build(article_with(TABLE, after="- 要点乙。"))


class DocsEmphasisTests(unittest.TestCase):
    def test_intact_emphasis_passes(self) -> None:
        blocks, _ = EMPHASIS.blocks_of(jsonml(first_bold=True))

        self.assertEqual(2, len(EMPHASIS.markdown_bold_spans(ARTICLE)))
        self.assertEqual([], EMPHASIS.missing_spans(ARTICLE, blocks))

    def test_bold_dropped_from_a_styled_paragraph_is_found_and_repaired(self) -> None:
        payload = jsonml(first_bold=False)
        blocks, _ = EMPHASIS.blocks_of(payload)
        ops, unresolved = EMPHASIS.repair_ops(ARTICLE, blocks)

        self.assertEqual(["这一句是重点。"], EMPHASIS.missing_spans(ARTICLE, blocks))
        self.assertEqual((1, 0), (len(ops), unresolved))
        self.assertEqual("p1", ops[0]["anchor"])
        repaired = ops[0]["content"][0]
        self.assertEqual(blocks[1][1], repaired[1])
        self.assertEqual("".join(n[2] for n in blocks[1][2:]), "".join(n[2] for n in repaired[2:]))
        self.assertEqual(
            [{"color": "#202124"}, {"color": "#202124", "bold": True}, {"color": "#202124"}],
            [node[1] for node in repaired[2:]],
        )
        fixed = copy.deepcopy(blocks)
        fixed[1] = repaired
        self.assertEqual([], EMPHASIS.missing_spans(ARTICLE, fixed))

    def test_cli_reports_counts_without_quoting_text(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "a.md").write_text(ARTICLE, encoding="utf-8")
            (root / "post.json").write_text(json.dumps(jsonml(first_bold=False), ensure_ascii=False), encoding="utf-8")
            script = str(Path(__file__).with_name("check_docs_emphasis.py"))
            checked = subprocess.run(
                [sys.executable, script, "check", "--markdown", str(root / "a.md"), "--jsonml", str(root / "post.json")],
                check=False, capture_output=True, text=True,
            )
            repaired = subprocess.run(
                [sys.executable, script, "repair-ops", "--markdown", str(root / "a.md"), "--jsonml", str(root / "post.json"),
                 "--output", str(root / "ops.json")],
                check=False, capture_output=True, text=True,
            )
            ops = json.loads((root / "ops.json").read_text(encoding="utf-8"))

        self.assertEqual(1, checked.returncode)
        self.assertEqual(1, json.loads(checked.stdout)["bold_spans_missing"])
        self.assertEqual(0, repaired.returncode, repaired.stdout)
        self.assertEqual(1, len(ops))
        for output in (checked.stdout, repaired.stdout):
            self.assertNotIn("重点", output)
            self.assertNotIn(temp_dir, output)


if __name__ == "__main__":
    unittest.main()
