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


SYNC = _load("sync_article_index")
VALIDATOR = _load("validate_index_structure")
SCRIPT = Path(__file__).with_name("sync_article_index.py")

LIST = {"level": 0, "listId": "list.recent", "type": "unordered"}
MAIN_LIST = {"level": 0, "listId": "list.main", "type": "unordered"}
PLAIN = {"color": "#202124"}
NOTE = {"color": "#5f6368", "sz": 9.0}


def link(url: str) -> dict:
    return {"color": "#202124", "link": {"url": url}}


def recent_item(n: int) -> list:
    return [
        "p", {"id": f"r{n}", "lh": 1.45, "list": dict(LIST)},
        ["text", dict(PLAIN), "主线 02｜"],
        ["text", link(f"https://example.com/a{n}"), f"旧文{n}"],
        ["text", dict(PLAIN), f" — 2026.10.{30 - n:02d} · 摘要{n}。"],
    ]


def main_item(n: int) -> list:
    return [
        "p", {"id": f"m{n}", "lh": 1.45, "list": dict(MAIN_LIST)},
        ["text", link(f"https://example.com/a{n}"), f"旧文{n}"],
        ["text", dict(PLAIN), f" — 2026.10.{30 - n:02d} · 说明{n}。"],
    ]


def preimage(recent: int = 8, logs: int = 3) -> dict:
    rule = lambda i: ["p", {"id": f"rule{i}"}, ["custom", {"kind": "dividerLine"}]]  # noqa: E731
    body = [
        "root", {"paper": "A3"},
        ["h1", {"id": "h1"}, ["text", {}, "示例索引"]],
        ["p", {"id": "date"}, ["text", dict(NOTE), "2026 年 10 月 30 日"]],
        ["p", {"id": "img"}, ["image", {"src": "x"}]],
        ["h2", {"id": "recent"}, ["text", {}, "最近更新"]],
        *[recent_item(n) for n in range(recent)],
        rule(1),
        ["h2", {"id": "h02"}, ["text", {}, "02｜主线乙"]],
        ["p", {"id": "first"}, ["text", {}, "首选阅读"]],
        main_item(0),
        ["p", {"id": "more"}, ["text", {}, "继续阅读"]],
        *[main_item(n) for n in range(1, recent)],
        rule(2),
        ["p", {"id": "count"}, ["text", dict(NOTE), "收录口径｜本页当前列出 8 篇去重文章；其余不计入。"]],
        ["p", {"id": "updated"}, ["text", dict(NOTE), "更新时间｜2026.10.30"]],
        *[["p", {"id": f"log{n}"}, ["text", dict(NOTE), f"本次更新｜2026.10.{20 + n} · 记录{n}。"]] for n in range(logs)],
    ]
    return {"data": {"result": {"version": 40, "body": body}}}


ARTICLE = {
    "url": "https://example.com/new",
    "title": "新文章",
    "mainline": "02",
    "date": "2026.11.11",
    "recent_summary": "最近更新里的一句话。",
    "mainline_summary": "主线里的一句话。",
}


def apply_ops(payload: dict, ops: list[dict]) -> dict:
    """A tiny model of the Docs behaviour: insert after anchor, replace in place, delete."""
    post = copy.deepcopy(payload)
    body = post["data"]["result"]["body"]
    counter = 0
    for op in ops:
        index = next(i for i, b in enumerate(body) if isinstance(b, list) and isinstance(b[1], dict) and b[1].get("id") == op["anchor"])
        if op["op"] == "delete":
            del body[index]
            continue
        content = copy.deepcopy(op["content"])
        for block in content:
            if "id" not in block[1]:
                counter += 1
                block[1] = {"id": f"new{counter}", **block[1]}
        body[index + 1 if op["op"] == "insert" else index:index + 1] = content
    post["data"]["result"]["version"] += 1
    return post


class SyncArticleIndexTests(unittest.TestCase):
    def setUp(self) -> None:
        self.pre = preimage()
        self.built = SYNC.build_plan(self.pre, dict(ARTICLE))
        self.post = apply_ops(self.pre, self.built["ops"])

    def test_one_publication_adds_two_list_items_and_keeps_the_limit(self) -> None:
        plan = self.built["plan"]

        self.assertEqual({"before": 8, "after": 8, "left_section": 1, "limit": 8}, plan["recent_updates"])
        self.assertEqual("8 -> 9", plan["article_count"])
        self.assertEqual({"before": 3, "after": 3}, plan["log_entries"])
        result = SYNC.verify(self.pre, self.post, self.built["expected_body"], plan)
        self.assertTrue(result["ok"], result)

    def test_expected_markdown_passes_both_form_validators(self) -> None:
        raw = self.built["expected_markdown"].encode("utf-8")
        recent = VALIDATOR.check_recent_updates(
            raw,
            required=True,
            expect={"url": ARTICLE["url"], "title": ARTICLE["title"], "mainline": "02", "date": "2026.11.11"},
        )

        self.assertEqual([], recent["findings"])
        self.assertEqual(8, recent["entry_count"])
        self.assertEqual([], VALIDATOR.check_mainline_entries(raw)["findings"])
        self.assertIn("2026 年 11 月 11 日", self.built["expected_markdown"])
        self.assertIn("更新时间｜2026.11.11", self.built["expected_markdown"])
        self.assertNotIn("记录0", self.built["expected_markdown"])

    def test_new_items_copy_the_neighbouring_list_and_leaf_attributes(self) -> None:
        _, blocks, _ = SYNC.body_blocks(self.post)
        recent_new = next(b for b in blocks if SYNC.text(b).startswith("主线 02｜新文章"))
        main_new = next(b for b in blocks if SYNC.text(b).startswith("新文章 — "))

        self.assertEqual(LIST, recent_new[1]["list"])
        self.assertEqual(MAIN_LIST, main_new[1]["list"])
        self.assertEqual([PLAIN, link(ARTICLE["url"]), PLAIN], [leaf[1] for leaf in SYNC.leaves(recent_new)])
        self.assertEqual("主线 02｜新文章 — 2026.11.11 · 最近更新里的一句话。", SYNC.text(recent_new))
        self.assertEqual("新文章 — 2026.11.11 · 主线里的一句话。", SYNC.text(main_new))

    def test_inserts_precede_replaces_so_anchors_stay_addressable(self) -> None:
        kinds = [op["op"] for op in self.built["ops"]]

        self.assertEqual(sorted(kinds, key=["insert", "replace", "delete"].index), kinds)

    def test_unsafe_preimages_are_refused(self) -> None:
        mixed = preimage()
        body = mixed["data"]["result"]["body"]
        index = next(i for i, b in enumerate(body) if isinstance(b, list) and b[1].get("id") == "r0")
        del body[index][1]["list"]  # a paragraph inside 最近更新
        already = dict(ARTICLE, url="https://example.com/a3")
        orphan = preimage()
        orphan_body = orphan["data"]["result"]["body"]
        del orphan_body[next(i for i, b in enumerate(orphan_body) if isinstance(b, list) and b[1].get("id") == "m7")]

        cases = {
            "normalize the section first": (mixed, ARTICLE),
            "already present": (self.pre, already),
            "no entry under any mainline": (orphan, ARTICLE),
            "must be YYYY.MM.DD": (self.pre, dict(ARTICLE, date="11.11")),
            "mainline heading was not found": (self.pre, dict(ARTICLE, mainline="09")),
        }
        for message, (payload, article) in cases.items():
            with self.subTest(message=message):
                with self.assertRaisesRegex(SYNC.PlanError, message):
                    SYNC.build_plan(payload, dict(article))

    def test_verify_rejects_a_post_image_that_differs_from_the_plan(self) -> None:
        tampered = copy.deepcopy(self.post)
        body = tampered["data"]["result"]["body"]
        del body[next(i for i, b in enumerate(body) if isinstance(b, list) and b[1].get("id") == "m7")]  # a7 left 最近更新, so this was its last entry
        result = SYNC.verify(self.pre, tampered, self.built["expected_body"], self.built["plan"])

        self.assertFalse(result["ok"])
        self.assertFalse(result["checks"]["no_article_lost"])
        self.assertFalse(result["checks"]["body_equals_expected_ignoring_new_ids"])

    def test_verify_ignores_ids_and_false_flags_that_docs_normalizes(self) -> None:
        saved = copy.deepcopy(self.post)
        for block in saved["data"]["result"]["body"][2:]:
            for node in block[2:]:
                if isinstance(node, list) and node[0] == "text":
                    node[1].pop("code", None)
        expected = copy.deepcopy(self.built["expected_body"])
        for block in expected:
            for node in block[2:]:
                if isinstance(node, list) and node[0] == "text":
                    node[1]["code"] = False
        result = SYNC.verify(self.pre, saved, expected, self.built["plan"])

        self.assertTrue(result["checks"]["body_equals_expected_ignoring_new_ids"], result)

    def test_cli_plan_and_verify_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "pre.json").write_text(json.dumps(self.pre, ensure_ascii=False), encoding="utf-8")
            planned = subprocess.run(
                [
                    sys.executable, str(SCRIPT), "plan", "--preimage", str(root / "pre.json"), "--out-dir", str(root / "work"),
                    "--url", ARTICLE["url"], "--title", ARTICLE["title"], "--mainline", "02", "--date", "2026.11.11",
                    "--recent-summary", ARTICLE["recent_summary"], "--mainline-summary", ARTICLE["mainline_summary"],
                ],
                check=False, capture_output=True, text=True,
            )
            ops = json.loads((root / "work/index-update-ops.json").read_text(encoding="utf-8"))
            (root / "post.json").write_text(json.dumps(apply_ops(self.pre, ops), ensure_ascii=False), encoding="utf-8")
            verified = subprocess.run(
                [sys.executable, str(SCRIPT), "verify", "--preimage", str(root / "pre.json"), "--postimage", str(root / "post.json"), "--work-dir", str(root / "work")],
                check=False, capture_output=True, text=True,
            )
            refused = subprocess.run(
                [sys.executable, str(SCRIPT), "verify", "--preimage", str(root / "pre.json"), "--postimage", str(root / "pre.json"), "--work-dir", str(root / "work")],
                check=False, capture_output=True, text=True,
            )

        self.assertEqual(0, planned.returncode, planned.stdout + planned.stderr)
        self.assertEqual(0, verified.returncode, verified.stdout + verified.stderr)
        self.assertEqual(1, refused.returncode)
        self.assertNotIn(temp_dir, planned.stdout + verified.stdout)


if __name__ == "__main__":
    unittest.main()
