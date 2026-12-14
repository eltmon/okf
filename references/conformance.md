# OKF Conformance Gate

The gate is deterministic and scriptable. It decides whether a bundle is OKF-conformant; it does not judge prose quality.

## Exit Codes

| Exit | Meaning |
| --- | --- |
| 0 | No conformance errors. |
| 1 | Lint findings only. |
| 2 | Conformance errors, or strict mode promoted lint findings. |

## ERROR Codes

- `E_FRONTMATTER_PARSE`: a concept has no parseable YAML frontmatter block.
- `E_TYPE_MISSING`: a concept frontmatter block omits `type`.
- `E_TYPE_EMPTY`: a concept has `type` but the value is empty.
- `E_RESERVED_FRONTMATTER`: reserved `index.md` or `log.md` has frontmatter where it is not permitted.
- `E_RESERVED_AS_CONCEPT`: a reserved filename is treated as a concept document.

## LINT Codes

- `L_DESCRIPTION_MISSING`: a concept has no one-line `description`.
- `L_BROKEN_LINK`: a concept link points to a missing in-bundle target.
- `L_INDEX_STALE`: generated `index.md` content does not match concepts.
- `L_LOG_STALE`: generated `log.md` content is missing an expected entry.
- `L_CONCEPT_OVERSIZED`: a concept should be split for readability or embedding quality.
- `L_CITATION_MISSING`: body claims appear source-backed but no citation section exists.
- `L_SECTION_ID_DUPLICATE`: more than one top-level heading in a concept uses the same section ID (`{#section-id}`); see `references/sections.md`.
- `L_SECTION_ID_INVALID`: a heading's attribute block does not match the section ID grammar, so it stays literal heading text.
- `L_INBOUND_INVALID`: `references/inbound.yaml` does not match its schema; the message is the schema error.
- `L_INBOUND_UNRESOLVED`: an address cited in `references/inbound.yaml` does not resolve; the message names the document title, the address and the reason.

## Diff-Lint Rule

`diff_lint.py` compares base and head. Pre-existing findings do not block. New lint findings exit 1. New conformance errors exit 2.
