# Recent-update entry form behavior

This evaluation preserves a format-drift regression in the maintained article index. It covers the `## 最近更新` section and, since the same drift existed there, the article entries under each mainline heading.

## RED baseline observed on 2026-11-11

The index was designed with one enlarged title paragraph plus one note paragraph for the newest article, followed by a list of earlier updates. Rotating that pair needed two operations on every publication: insert the new pair, then demote the previous pair into a list item. Several consecutive publications performed only the first operation, so the section accumulated a stack of title-and-note pairs above a list whose own items disagreed about the dash, the date, and the year.

Nothing stopped it:

- The Skill said to prepend an entry with the mainline, title link, date, and summary, but named no block form, so each run copied the newest neighbouring entry.
- `validate_index_structure.py` compared headings, the link set, and images only. A section with mixed forms passed `compare` as long as the links were present.
- The dual-placement check counted link occurrences, not the form of the entry that held them.
- `--remote-format auto` treated a raw Docs readback as pure HTML because of its HTML masthead and lost every Markdown heading and link, which pushed runs toward ad hoc verification scripts instead of the shared validator.

## GREEN expectation

- `## 最近更新` contains one block form: a single-level unordered list, newest first, one item per article, written as `主线 NN｜[主标题](文章 URL) — YYYY.MM.DD · 一句话进展`.
- A new article is inserted as the first item of the existing list, reusing that list's identity and the inline attributes of the current first item. One publication is one inserted list item; there is no second step to forget.
- A standalone title paragraph followed by a note paragraph is rejected as `recent_updates_non_list_block`, even when earlier entries on the live page look that way.
- A list item missing the mainline prefix, the single title link, the dash, the full `YYYY.MM.DD` date, or the summary is rejected as `recent_updates_entry_form`.
- Entries out of date order are rejected as `recent_updates_order`; a repeated article is rejected as `recent_updates_duplicate_target`.
- `recent-updates --expect-url … --expect-title … --expect-mainline … --expect-date …` fails when the published article is absent from the list or present with a different title, mainline, or date. An article that exists only as a paragraph pair counts as absent.
- `capture` records every recent-update entry in the structure contract, and `compare` requires the remote list to match it entry for entry. `compare` also runs the form check on the local source and on the remote, so a contract captured from a malformed section cannot certify a malformed remote.
- When the fetched section already mixes forms, the run normalizes the whole section in the same authorized update, keeping every article's link, mainline, date, and summary, or stops at `article_docs_verified_index_blocked`. It does not add another entry on top.
- `## 最近更新` holds at most 8 items (`recent_updates_over_limit`); older articles stay under their mainline, and the planner refuses to drop an item whose article has no mainline entry.
- The index ops are produced by `sync_article_index.py plan` and checked by `sync_article_index.py verify`; each run no longer writes its own planner and verifier.
- `--remote-format auto` reads a raw Docs readback (HTML masthead, Markdown body) with its headings, links, images, and recent-update entries intact.

## Non-regression controls

- The dual-placement invariant is unchanged: the article still appears under its owning mainline and in `## 最近更新`, and existing links are preserved.
- The recent-updates check stops at the first heading or horizontal rule after `## 最近更新`. Entries under `NN｜` headings are judged by the mainline form `[主标题](文章 URL) — YYYY.MM.DD · 一句话说明` through `mainline-entries`, where order is editorial and labels or notes stay paragraphs.
- Validation output names finding codes and block positions only. It never quotes titles, link targets, or summaries, so it can be kept in a redacted evidence projection.
- A hub page without a `## 最近更新` section is unaffected unless the check is invoked directly.
