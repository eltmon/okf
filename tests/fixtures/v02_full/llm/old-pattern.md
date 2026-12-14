---
type: Concept
title: Old pattern
description: Retrieval through an embedding index instead of index files.
sources:
  - id: karpathy-gist
    resource: /references/karpathy-gist.md
  - id: c2
    resource: https://x.com/karpathy/status/2039805659525644595
generated:
  by: claude-code/claude-opus-5-5
  at: 2026-10-03T00:00:00Z
status: deprecated
contested:
  - claim: A wiki of this size needs embedding-based retrieval.
    sides:
      - source: karpathy-gist
        says: Index files avoid the need for embedding-based RAG infrastructure.
      - source: c2
        says: About 100 sources and 400K words worked without RAG.
    noted: 2026-10-03T00:00:00Z
---

# Old pattern

Earlier notes assumed every bundle needs a vector index. The sources disagree with that claim.
