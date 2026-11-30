#!/usr/bin/env python3
"""Regression test for the article-index recent-updates publication contract."""

from __future__ import annotations

import importlib.util
import re
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[5]
DOC_WRITING_SKILL = REPO_ROOT / "plugins/human-internal-writing/skills/doc-writing/SKILL.md"
PUBLISHING_SKILL = REPO_ROOT / "plugins/human-internal-writing/skills/publishing-kstack-articles/SKILL.md"
DOCS_PUBLICATION_REFERENCE = REPO_ROOT / "plugins/human-internal-writing/skills/publishing-kstack-articles/references/docs-publication.md"
RELEASE_CONTRACT_REFERENCE = REPO_ROOT / "plugins/human-internal-writing/skills/publishing-kstack-articles/references/release-contract.md"
ENTRY_FORM_EVALUATION = REPO_ROOT / "plugins/human-internal-writing/skills/publishing-kstack-articles/evals/recent-updates-entry-form.md"

_SPEC = importlib.util.spec_from_file_location(
    "validate_index_structure", Path(__file__).with_name("validate_index_structure.py")
)
VALIDATOR = importlib.util.module_from_spec(_SPEC)
assert _SPEC and _SPEC.loader
_SPEC.loader.exec_module(VALIDATOR)


class RecentUpdatesContractTest(unittest.TestCase):
    def test_doc_writing_requires_dual_index_placement(self) -> None:
        text = DOC_WRITING_SKILL.read_text(encoding="utf-8")

        self.assertIn("最近更新", text)
        self.assertRegex(text, r"主线.{0,120}最近更新|最近更新.{0,120}主线")
        self.assertIn("仅更新主线不算同步完成", text)
        self.assertIn("article_docs_verified_index_blocked", text)

    def test_publishing_skill_requires_recent_update_readback(self) -> None:
        text = PUBLISHING_SKILL.read_text(encoding="utf-8")

        self.assertIn("最近更新", text)
        self.assertIn("recent_updates", text)
        self.assertIn("仅更新主线不算同步完成", text)
        self.assertIn("article_docs_verified_index_blocked", text)
        self.assertRegex(text, r"远端回读.{0,180}最近更新")

    def test_docs_publication_reference_preserves_the_same_invariant(self) -> None:
        text = DOCS_PUBLICATION_REFERENCE.read_text(encoding="utf-8")

        self.assertIn("recent_updates", text)
        self.assertIn("mainline and in `## 最近更新`", text)
        self.assertIn("远端回读", text)

    def test_every_policy_text_states_the_single_recent_update_entry_form(self) -> None:
        for path in (
            PUBLISHING_SKILL,
            DOCS_PUBLICATION_REFERENCE,
            RELEASE_CONTRACT_REFERENCE,
            DOC_WRITING_SKILL,
            ENTRY_FORM_EVALUATION,
        ):
            with self.subTest(path=path.name):
                text = path.read_text(encoding="utf-8")
                self.assertIn(VALIDATOR.RECENT_UPDATES_FORM, text)
                self.assertIn("recent-updates", text)

    def test_publishing_skill_forbids_the_title_plus_note_pair_and_copying_neighbours(self) -> None:
        text = PUBLISHING_SKILL.read_text(encoding="utf-8")

        self.assertIn("### Entry form in `## 最近更新`", text)
        self.assertIn("standalone title paragraph followed by a note paragraph", text)
        self.assertIn("not a pattern to copy", text)
        self.assertIn("first item of the existing list", text)
        self.assertIn('scripts/validate_index_structure.py" recent-updates', text)
        self.assertIn("--expect-url", text)
        self.assertRegex(text, r"normalize the whole section in the same update")
        # The stop conditions must name the form, not only the dual placement.
        stop_conditions = text.split("## Stop conditions", 1)[1]
        self.assertIn("anything other than list items in the required form", stop_conditions)

    def test_docs_publication_reference_shows_the_list_item_insert_and_the_check(self) -> None:
        text = DOCS_PUBLICATION_REFERENCE.read_text(encoding="utf-8")

        self.assertIn("## Recent-update entry form", text)
        self.assertIn('"op": "insert"', text)
        self.assertIn("copied from the current first item", text)
        self.assertIn('scripts/validate_index_structure.py" recent-updates', text)
        self.assertIn("recent_updates_*", text)

    def test_entry_form_regression_is_recorded_as_an_evaluation(self) -> None:
        text = ENTRY_FORM_EVALUATION.read_text(encoding="utf-8")

        for needle in (
            "RED baseline",
            "GREEN expectation",
            "recent_updates_non_list_block",
            "recent_updates_entry_form",
            "recent_updates_order",
            "article_docs_verified_index_blocked",
        ):
            self.assertIn(needle, text)

    def test_policy_names_the_limit_mainline_form_planner_and_emphasis_check(self) -> None:
        skill = PUBLISHING_SKILL.read_text(encoding="utf-8")
        reference = DOCS_PUBLICATION_REFERENCE.read_text(encoding="utf-8")
        contract = RELEASE_CONTRACT_REFERENCE.read_text(encoding="utf-8")

        self.assertEqual(8, VALIDATOR.RECENT_UPDATES_MAX_ENTRIES)
        for text in (skill, reference, contract, DOC_WRITING_SKILL.read_text(encoding="utf-8")):
            self.assertIn(VALIDATOR.MAINLINE_ENTRY_FORM, text)
            self.assertIn("sync_article_index.py", text)
        for text in (skill, reference):
            self.assertIn("at most 8 items", text)
            self.assertIn("at most 50 ops", text)
            self.assertIn("mainline-entries", text)
            self.assertIn("check_docs_emphasis.py", text)
            self.assertRegex(text, r"title match (alone )?is not identity")
        self.assertIn("build_docs_source.py", skill)
        stop_conditions = skill.split("## Stop conditions", 1)[1]
        for needle in ("more than 8 items", "sync_article_index.py", "chosen by title alone", "no longer bold"):
            self.assertIn(needle, stop_conditions)
        for script in ("sync_article_index.py", "check_docs_emphasis.py", "build_docs_source.py"):
            self.assertTrue(Path(__file__).with_name(script).is_file(), script)

    def test_validator_rejects_the_drift_the_policy_describes(self) -> None:
        conforming = (
            "## 最近更新\n\n"
            "- 主线 02｜[甲](https://example.com/a) — 2026.11.11 · 摘要甲。\n"
            "- 主线 06｜[乙](https://example.com/b) — 2026.11.09 · 摘要乙。\n\n---\n"
        )
        drifted = conforming.replace(
            "- 主线 02｜[甲](https://example.com/a) — 2026.11.11 · 摘要甲。",
            "[甲](https://example.com/a)\n\n2026.11.11 · 主线 02｜摘要甲。\n",
        )

        self.assertEqual([], VALIDATOR.check_recent_updates(conforming.encode("utf-8"))["findings"])
        self.assertEqual(
            {"recent_updates_non_list_block"},
            {
                finding["code"]
                for finding in VALIDATOR.check_recent_updates(drifted.encode("utf-8"))["findings"]
            },
        )


if __name__ == "__main__":
    unittest.main()
