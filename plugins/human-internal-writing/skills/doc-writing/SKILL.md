---
name: doc-writing
description: Route a writing task through the smallest safe combination of evidence, editorial, Kim, Docs, image, and publication capabilities. Use when a task may involve enterprise sources or when doc-writing is being packaged for GitHub.
---

# Doc-writing

## Purpose

This is the primary entry point for `doc-writing`. It turns the author's writing method into a repeatable, evidence-led workflow while keeping enterprise data connectors outside the public repository.

This entry point owns classification and hand-off. It does not replace the editorial or connector Skills, and it must not copy Kim/Docs source content into reusable examples. For direct editorial work, it delegates to `writing-human-internal-longform`; that lower-level Skill remains available for advanced users who need to select `EDIT`, `EXPAND`, or `AUDIT` explicitly.

## Dependency profiles

Use [`config/skill-dependencies.json`](../../../config/skill-dependencies.json) and `scripts/check_dependencies.py` to resolve capabilities before reading enterprise sources:

- `generic` is self-contained and uses only the bundled editorial and optional publishing Skills;
- `kuaishou-internal` adds controlled-runtime capabilities for Docs read/write, Kim message retrieval, and read-only Onepoint meeting retrieval;
- enterprise dependencies are resolved by Skill name/capability, never by copying their implementation, data, URLs, tokens, cookies, or local paths into this repository.

When an internal capability is missing, stop with `blocked` and show the missing names. Do not silently install, substitute a browser scrape, or weaken a read-only boundary. An administrator may review the generated install plan and provision the approved internal Marketplace/runtime before retrying.

## Classify before reading sources

Capture five fields before drafting:

1. `source` — where the evidence lives;
2. `author` — whose judgment and voice must remain visible;
3. `reader` — who should change what after reading;
4. `change` — the decision, behavior, or action the article should cause;
5. `audience` — `internal`, `public_candidate`, or `public`.

Default to `internal` when the source is Kim, Docs, Onepoint, code, logs, or an enterprise meeting. `public_candidate` is a review state, not permission to publish. `public` requires a written clearance record and a clean public export.

## Route to the smallest capable Skill

Use the matrix in [references/enterprise-route-matrix.md](references/enterprise-route-matrix.md). The essential rules are:

- Kim history for one sender and a date range goes through `kim-sender-context`; keep retrieval local and read-only.
- Other Kim operations go through `kim-cli` and its declared sub-Skill (`kim-calendar`, `kim-contact`, `kim-im`, `kim-todo`, or `kim-vc`).
- Docs search and asset discovery go through `docs-cli` and the matching `docs-search`, `docs-view`, `docs-docs`, `docs-recommend`, `docs-security`, `docs-recycle-bin`, or `docs-sheets` reference.
- Ordinary Docs正文 and article writes go through `docs-cli` plus `docs-word`; meeting records go through `docs-meeting-record`.
- Article prose and evidence boundaries go through `writing-human-internal-longform`.
- Article packaging, image checks, Docs style checks, article readback, and index synchronization go through `publishing-kstack-articles`.

Never call hidden APIs, hand-write tokens, scrape browser state as a connector substitute, or bypass a connector's readback and authorization rules.

## The author's writing loop

The canonical loop is:

```text
OKR/mainline → concrete scene or business question → one central judgment
→ evidence ledger → narrative spine → draft → image plan → review
→ measurable experiment/action → Markdown freeze → Docs write/readback
→ maintained index update/readback
```

### 信息图质量约束

文章配图必须先通过信息架构检查，再进入视觉制作：从正文抽取最短主链路，让图的主结构严格对应文章中心判断；优先少量大模块、单一阅读方向和统一卡片语法；显式标出各系统的职责边界、人工接管点与停止条件；涉及失败时，画出失败分类及其如何回写或使 Context 失效。用户提供更成熟的参考图时，先比较叙事骨架并采用更清楚的结构，不因已有生成稿“看起来完成”而固守次优方案。图内文字必须使用正文稳定术语，所有容器四边留出内边距，检查对比度、截断和实际阅读宽度下的可读性；不能把设计方向画成已完成的生产能力。

对新稿或主题发生变化的演进稿，**不得把历史文章或通用框架图当作默认配图**。先做“图—文主题匹配”检查：如果图片不看标题也能原封不动地放进两篇无关文章，说明它过于通用，应调用 `imagegen` 重新生成主题专属图；用户仅提供图片用于指出问题或参考时，也不得据此自动复用。只有用户明确要求复用，或编辑审阅确认复用能更准确表达本文中心判断时，才允许复用，并在 `image-manifest.json` 中记录 `reuse_status`、`reuse_reason` 和 `topic_fit_check`。每张图都必须记录它对应的中心判断、所属章节和最短主链路；发现图中文字、职责边界或反馈路径与正文不一致时，回到信息架构阶段重做，不以“视觉上完成”放行。

### 最终 Docs 呈现门禁（强制）

本地 Markdown/HTML 样式校验通过，不等于文章已经美观或可交付。写入已有内网 Docs 时，优先使用经过校验的 Markdown + 图片 content zip，并以 `word +write --position REPLACE_ALL` 整体替换；不得把浏览器富文本粘贴当作首选发布路径。写入后必须对同一 `docId` 做新鲜远端回读或导出，逐项确认三行题头、H1/H2/H3 层级、正文左对齐、字号/颜色层次、段落留白、图片在对应章节、题注紧随图片、图片数量与原图分辨率。若本地合规而远端呈现错位、图片孤立、题注脱离或层级塌缩，状态保持未完成，回到发布修复，不得以“写入成功”或“validator 通过”放行。

### 避免重复的问题标签

后续新稿、演进稿和索引条目不得新增“回答的问题｜”作为固定段落或小节。该标签通常重复文章开头已经表达的判断，增加模板感而不增加信息；需要交代问题时，直接写进标题、副标题或自然段。已有历史内容中的“回答的问题｜”保留不追溯删除，除非用户明确要求改写。

### 专栏索引双位置不变量（强制）

每篇文章完成 Docs 创建或更新后，维护的专栏索引必须同时写入两个位置：

1. 正确的 OKR 主线下，作为首选阅读或继续阅读入口；
2. `## 最近更新`，作为同一篇文章的最新动态入口。

`最近更新` 条目必须保留所属主线、文章主标题链接、独立日期和一句进展摘要；链接文字只使用主标题，不把日期拼进标题。仅更新主线不算同步完成。`最近更新` 只有一种条目形式：单层列表项 `主线 NN｜[主标题](文章 URL) — YYYY.MM.DD · 一句话进展`，按日期从新到旧，新文章插在列表首位；不得再添加“标题段 + 说明段”的两段式条目，也不得照抄页面上不合格式的相邻条目。该节最多保留 8 条，更早的文章只列在所属主线下。主线下的文章条目同样是单个列表项 `[主标题](文章 URL) — YYYY.MM.DD · 一句话说明`。索引操作用 `publishing-kstack-articles` 的 `sync_article_index.py plan` 生成、`verify` 核对，不手写；写入前后都要用 `validate_index_structure.py recent-updates` 和 `mainline-entries` 检查。发布回读必须分别确认两处都指向本次文章 URL，且既有文章链接未被删除；任一条件不满足，状态保持 `article_docs_verified_index_blocked`，不得宣称 `docs_verified`。

Preserve the author's observation, trade-off, uncertainty, and requested action. Separate `Verified`, `Observed`, `Inference`, `Scenario`, `Proposal`, and `Unknown`; never turn a plausible interpretation into a fact.

Every article brief must name a result owner, baseline, deadline, acceptance evidence, and stop/rollback condition when it proposes action. Do not use Token count, code volume, or document completion as a substitute for user or business impact.

## Required hand-off artifacts

The router passes a small, inspectable bundle between stages:

- `article-brief.json` — reader, change, mainline, central judgment, and narrative spine;
- `evidence-ledger.json` — Claim IDs, source locators, evidence state, freshness, and sensitivity;
- `image-manifest.json` — 1–3 information-bearing images, alt text, caption, section, provenance, `reuse_status`, `reuse_reason`, `topic_fit_check`, and the article-specific narrative spine;
- `publication-receipt.json` — Markdown hash, Docs target, readback, and index synchronization evidence;
- `clearance.json` — only for `public` output: legal, security, business-owner decision and scope.

All artifacts must contain references or hashes, not raw Kim messages, raw Docs exports, access tokens, cookies, signed URLs, or personal identifiers.

## Failure-closed rules

Stop and surface a blocker when:

- the source, audience, mainline, or owner is ambiguous;
- a claim has no controlling source or its freshness is unknown;
- a Kim/Docs permission or readback is incomplete;
- the article has fewer than one information-bearing image or its image provenance is missing;
- a public export contains enterprise URLs, document IDs, credentials, personal information, or unapproved internal numbers;
- the maintained index does not contain the article in both its owning mainline and `## 最近更新`, or the two links fail to survive remote readback;
- `## 最近更新` holds any block that is not a list item in the single required form, or the `recent-updates` form check did not pass on the fresh remote readback;
- Markdown, article Docs, or the maintained index disagree after readback.

The public GitHub package contains this router, schemas, tests, and sanitized examples. Enterprise connector Skills remain installed in the controlled runtime and are referenced by name; their data and credentials are never vendored.
