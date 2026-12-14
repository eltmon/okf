---
type: Concept
title: Lifecycle
description: How an LLM wiki grows through ingest, query and lint.
tags: [llm-wiki]
sources:
  - id: karpathy-gist
    resource: /references/karpathy-gist.md
    title: LLM Wiki
    author: Andrej Karpathy
  - id: c2
    resource: https://x.com/karpathy/status/2039805659525644595
    title: LLM Knowledge Bases
generated:
  by: claude-code/claude-opus-5-5
  at: 2026-09-29T14:05:00Z
verified:
  by: human:eltmon
  at: 2026-10-01T09:00:00Z
status: stable
stale_after: 2027-03-29T00:00:00Z
---

# Lifecycle

An LLM wiki grows through three operations. Ingest reads a source and updates the pages it
touches. Query reads the index first and answers with citations. Lint looks for
contradictions, stale claims and orphan pages.

Answers worth keeping become new pages.[^karpathy-gist]

[^karpathy-gist]: "Good answers can be filed back into the wiki as new pages."
