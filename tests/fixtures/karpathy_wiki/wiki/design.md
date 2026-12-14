---
title: Design
type: Concept
area: architecture
tags: [design]
updated: "2026-12-02"
description: How the system is built, shown as two diagrams.
sources:
  - raw/notes/n1.md
---

# Design

The system has two moving parts.

![A request moving through the client, service and database.](assets/diagrams/demo-slug/demo-slu-01.svg)
*Figure: Request flow. Source: [Request flow](https://claude.ai/artifact/demo-slug), version v1.*

The same shape, kept as a Mermaid source diagram:

<!-- diagram: demo-slu-02 -->
```mermaid
graph LR
  Client --> Service --> Database
```
*Figure: Component graph. Source: [Component graph](https://claude.ai/artifact/demo-slug), version v1.*

See [Terms](terms.md) for the words used above, and the [Diagrams](diagrams.md) gallery for every diagram in this wiki.
