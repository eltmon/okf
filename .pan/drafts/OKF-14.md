# OKF-14: Stable section IDs and citeable section addresses for external references into a bundle

Issue: https://github.com/eltmon/okf/issues/14. Viewer counterpart (out of scope here): eltmon/overdeck#6566.
Planned 2026-12-14 in `pan plan --auto` mode against `main` at `d97b469c64`. Every file and line reference below was checked against that commit.

---

## 1. Glossary

- **Bundle**: a directory of OKF Markdown concepts. **Concept ID**: the concept's bundle-relative path without `.md` (`capture/kafka-capture-log`). Spec: `references/spec.md` §2.
- **ATX heading**: a line that matches the renderer's `HEADING` regex, `^ {0,3}(#{1,6})(?:[ \t]+(.*?))?[ \t]*$` (`scripts/publish_markdown.py`, line 17).
- **Top-level heading**: an ATX heading in a concept body that is not inside a fenced code block and not inside a blockquote. A blockquote line starts with `>` after at most 3 spaces, so `HEADING` never matches it. Only top-level headings can carry a section ID.
- **Attribute block**: a trailing `{#…}` on a heading line, for example `## Two layers {#two-layers}`. The shape is `\{#([^\s{}]*)\}` at the end of the heading text, preceded by a space, a tab, or the start of the text.
- **Section ID**: the text inside a *valid* attribute block on a top-level heading. It must match `^(?!fn-|fnref-)[a-z][a-z0-9-]*$`. Only explicit IDs are section IDs.
- **Derived anchor**: the HTML `id` that the renderer computes from heading text with `slugify` (`publish_markdown.py`, line 38) and a `-2`, `-3` … suffix on collision. Derived anchors are a renderer detail. They are not section IDs, and an address never resolves against one.
- **Section**: a top-level heading plus every following body line up to, but not including, the next top-level heading of the same or a higher level (fewer or equal `#`), or the end of the body. Trailing blank lines are dropped.
- **Address**: `concept-id` or `concept-id#section-id`. The address of the example section is `capture/kafka-capture-log#two-layers`.
- **Resolve**: map an address to a concept and, optionally, a section. Everything (validator, extraction, publisher) resolves through the same two functions in `okf_common.py`: `parse_address` and `body_sections`.
- **Inbound file**: the optional bundle file `references/inbound.yaml`. It lists external documents (decks, tickets, web pages) and the addresses each one cites.
- **Vendored scripts**: `templates/repo/.okf/scripts/{okf_common,validate,reindex,diff_lint}.py`. `/okf init` copies them into every new bundle, and bundle CI (`templates/repo/.github/workflows/conformance.yml`) runs them with only Python 3 and PyYAML. Today they are byte-identical to `scripts/`, but nothing enforces that.
- **LINT / ERROR tiers**: the two finding tiers in `scripts/validate.py` (lines 15–16). `validate.py` exits 1 for LINT-only findings, 2 for ERROR findings, and 2 for LINT findings under `--strict` (`exit_code`, line 99).

## 2. Problem and context

A document outside a bundle often needs to point at one section of a concept. Today nothing makes that stable:

- The spec defines concept IDs only (`references/spec.md` lines 68–70). It says nothing about anchors or section IDs.
- `publish.py` keeps a `#fragment` on links to public concepts (`scripts/publish_render.py` `make_resolver`, line 41: `return f"{href}#{target.fragment}" if target.fragment else href`). But the page's anchors are derived from heading text (`_Context.heading_id`, `publish_markdown.py` line 59). Renaming a heading silently breaks every external link to it.
- The renderer does not understand `{#id}` today. A probe on `d97b469c64` rendered `## Two layers {#two-layers}` as `<h2 id="two-layers-two-layers">Two layers {#two-layers}</h2>`.
- The renderer can emit duplicate `id` attributes. The probe rendered `## A`, `## A`, `## A 2` as `id="a"`, `id="a-2"`, `id="a-2"`, because `heading_id` counts per base slug and never checks the set of IDs already used.
- `validate.py` and `/okf lint` cannot see external references at all.

## 3. Requirements

### Functional

- **FR-1** A top-level heading whose text ends in a valid attribute block has that section ID. Closing `#` sequences are stripped before and after the attribute block, so `## T {#x} ##` and `## T ## {#x}` both give text `T` and ID `x`.
- **FR-2** An attribute block whose content does not match the section ID grammar is not a section ID. It stays as literal heading text in every output. An escaped block (`\{#x\}`) or a block inside a code span is not an attribute block, because the `{` is not preceded by whitespace or the start of the text.
- **FR-3** `publish.py` renders a top-level heading that has a section ID with `id="<section-id>"`, and the attribute block does not appear in the heading text. Changing the heading text does not change the `id`.
- **FR-4** Derived anchors never take a section ID used anywhere in the same document, and never repeat an `id` already emitted on the page. Derived anchors for documents without attribute blocks stay as they are today, except in the duplicate case above, which now gets the next free suffix.
- **FR-5** The attribute block never appears in published text: not in heading HTML, not in the site title, not in a directory index page title, and not in `search-index.json` text.
- **FR-6** `validate.py` reports `L_SECTION_ID_DUPLICATE` once for each section ID that more than one top-level heading in a concept uses.
- **FR-7** `validate.py` reports `L_SECTION_ID_INVALID` for each top-level heading whose attribute block has the attribute shape but fails the grammar.
- **FR-8** `okf_common.parse_address` accepts exactly `concept-id` or `concept-id#section-id`. `okf_common.resolve_address` resolves an address against a bundle and reports `ok`, `malformed`, `concept-missing` or `section-missing`, with a reason string.
- **FR-9** `/okf extract` (`scripts/search.py`) returns only the cited section when the query is an address with a `#`, prints its text, and exits 2 with the reason when the address does not resolve.
- **FR-10** `okf_common.load_inbound` reads `references/inbound.yaml` with a strict schema. An absent file is not an error.
- **FR-11** `validate.py` reports `L_INBOUND_UNRESOLVED` for each cited address that does not resolve. The message names the external document's title and the address. When a heading without a section ID would derive exactly the missing ID, the message adds a hint to add the attribute block.
- **FR-12** `validate.py` reports `L_INBOUND_INVALID` for each schema error in `references/inbound.yaml`.
- **FR-13** A published concept page shows a "Referenced from" list of `visibility: public` inbound documents that cite the concept or one of its sections. Titles and URLs are redacted and scanned by `--check`. Only `http`/`https` URLs become links.
- **FR-14** An invalid `references/inbound.yaml` stops `publish.py` (both modes) with `P_INBOUND_INVALID` and exit 2, and writes nothing.
- **FR-15** `references/sections.md` states the whole convention. `references/spec.md` says in its vendoring header that the convention is a local extension. `SKILL.md`, `references/publish.md`, `references/conformance.md`, `references/lint-prompt.md` and `docs/USAGE.md` describe the parts that concern them.

### Non-functional

- **NFR-1** Stdlib plus PyYAML only, and Python 3.10 syntax (no `match`-statement need, no 3.11+ APIs). No new dependency, no `pyproject.toml`.
- **NFR-2** A bundle that has no attribute blocks and no `references/inbound.yaml` produces the same `validate.py` findings as before. The publish fixture bundle produces the same concept pages, index pages, `search.html` and `search-index.json` bytes; only `assets/style.css` changes, by one selector. Every test that exists on `d97b469c64` passes without edits.
- **NFR-3** `templates/repo/.okf/scripts/okf_common.py` and `templates/repo/.okf/scripts/validate.py` stay byte-identical to `scripts/okf_common.py` and `scripts/validate.py`, and a test enforces this for all four vendored files.
- **NFR-4** No validate message contains a line number. `diff_lint.py` keys findings on tier, code, path and message (`validate.py` `Finding.key`, line 27), so a line number would turn every edit above a finding into a "new" finding.
- **NFR-5** No script imports or calls Overdeck or `pan`.
- **NFR-6** Publish findings never echo matched text. Validate messages may name section IDs, addresses and document titles, because those are the user's own identifiers in a private bundle.

## 4. Design (decisions made)

### 4.1 Where the code lives

All parsing lives in `scripts/okf_common.py`, because the vendored `validate.py` can import only the four vendored files. `publish_markdown.py`, `publish_model.py`, `publish_search.py`, `publish_render.py` and `search.py` import from `okf_common`. `publish_markdown.py` stops defining its own `FENCE_OPEN`, `HEADING`, `HEADING_CLOSE`, `_closes_fence` and `slugify`, and imports them, so the scanner and the renderer cannot drift on what a heading or a fence is.

New names in `okf_common.py` (append after `iter_concept_paths`, line 174):

```python
# Moved verbatim from publish_markdown.py lines 15, 17, 18, 38-39 and 99-101.
FENCE_OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})\s*([^\s`]*)")
HEADING = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?[ \t]*$")
HEADING_CLOSE = re.compile(r"(?:^|[ \t]+)#+$")
SECTION_ATTRIBUTE = re.compile(r"(?:^|[ \t]+)\{#([^\s{}]*)\}$")
SECTION_ID = re.compile(r"^(?!fn-|fnref-)[a-z][a-z0-9-]*$")


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def closes_fence(line: str, fence: str) -> bool:
    stripped = line.strip()
    return len(stripped) >= len(fence) and set(stripped) == {fence[0]} and len(line) - len(line.lstrip(" ")) <= 3


def is_valid_section_id(value: str) -> bool:
    return SECTION_ID.match(value) is not None


def parse_heading_text(raw: str) -> tuple[str, str | None, str | None]:
    """Return (display text, section ID or None, invalid attribute content or None) for heading text."""
    text = HEADING_CLOSE.sub("", raw).strip()
    match = SECTION_ATTRIBUTE.search(text)
    if match is None:
        return text, None, None
    candidate = match.group(1)
    if not is_valid_section_id(candidate):
        return text, None, candidate
    return HEADING_CLOSE.sub("", text[: match.start()]).strip(), candidate, None


@dataclass(frozen=True)
class Section:
    level: int  # 1-6
    text: str  # display text, attribute block removed
    section_id: str | None  # valid explicit ID, else None
    invalid_id: str | None  # attribute content that failed the grammar, else None
    line: int  # 1-based body line of the heading
    end_line: int  # 1-based last body line of the section, inclusive


def body_sections(body: str) -> list[Section]:
    """Return every top-level ATX heading of ``body`` as a Section, in order."""
```

`body_sections` algorithm (the renderer's own rules):

1. `lines = normalize_newlines(body).split("\n")`; `fence = None`.
2. For each line, numbered from 1: if `fence` is set, clear it when `closes_fence(line, fence)` and skip the line. Else, if `FENCE_OPEN.match(line)`, set `fence` to group 1 and skip. Else, if `HEADING.match(line)`, record `(level=len(group 1), line number)` and `parse_heading_text(group 2 or "")`.
3. `end_line` of heading *k* is the line before the next recorded heading whose level is `<=` heading *k*'s level, or `len(lines)`. Then step back over blank lines, but never above the heading's own line.

```python
def section_text(body: str, section: Section) -> str:
    lines = normalize_newlines(body).split("\n")
    return "\n".join(lines[section.line - 1 : section.end_line]) + "\n"
```

`section_text` returns raw source lines, attribute block included.

### 4.2 Addresses

```python
ADDRESS_SEGMENT = re.compile(r"^[^\s#/\\]+$")


def parse_address(address: str) -> tuple[str, str | None] | None:
    """Split ``concept-id`` or ``concept-id#section-id``; return None when malformed."""
    concept_id, hash_sign, section_id = address.partition("#")
    segments = concept_id.split("/")
    if not concept_id or concept_id.endswith(".md"):
        return None
    if any(not ADDRESS_SEGMENT.match(s) or s in (".", "..") or s.startswith(".") for s in segments):
        return None
    if hash_sign and not is_valid_section_id(section_id):
        return None
    return concept_id, (section_id if hash_sign else None)


@dataclass(frozen=True)
class AddressResolution:
    status: str  # "ok" | "malformed" | "concept-missing" | "section-missing"
    concept_id: str  # "" when malformed
    section_id: str | None
    reason: str  # "" when ok
    concept: ConceptDocument | None  # set when the concept parsed
    section: Section | None  # set when ok and a section was asked for


def resolve_address(bundle_root: Path, address: str) -> AddressResolution:
```

`resolve_address` rules, with the exact reason strings (validate and `search.py` print them):

| Case | status | reason |
| --- | --- | --- |
| `parse_address` returns None | `malformed` | `the address is malformed; use concept-id or concept-id#section-id` |
| last segment is `index` or `log`, or `<bundle>/<concept-id>.md` is not a file | `concept-missing` | `concept <cid> does not exist` |
| the file exists but `parse_concept` raises `OkfError`, `yaml.YAMLError` or `UnicodeDecodeError` | `concept-missing` | `concept <cid> does not parse` |
| no `#` part | `ok` | `` |
| no section of the body has `section_id == sid` | `section-missing` | `concept <cid> has no section ID <sid>` plus the hint below |
| otherwise | `ok` (first matching section) | `` |

Hint: when a section of that body has `section_id is None` and `slugify(section.text) == sid`, append `; heading "<section.text>" could take {#<sid>}` for the first such section.

A section ID that more than one heading uses resolves to the first heading. `validate.py` reports the duplicate separately.

### 4.3 Renderer (`scripts/publish_markdown.py`)

Before (lines 52–63):

```python
@dataclass
class _Context:
    resolve_link: LinkResolver
    footnote_defs: dict[str, str] = field(default_factory=dict)
    footnote_order: list[str] = field(default_factory=list)
    slug_counts: dict[str, int] = field(default_factory=dict)

    def heading_id(self, text: str) -> str:
        base = slugify(text) or "section"
        count = self.slug_counts.get(base, 0) + 1
        self.slug_counts[base] = count
        return base if count == 1 else f"{base}-{count}"
```

After:

```python
@dataclass
class _Context:
    resolve_link: LinkResolver
    reserved_ids: frozenset[str] = frozenset()
    footnote_defs: dict[str, str] = field(default_factory=dict)
    footnote_order: list[str] = field(default_factory=list)
    slug_counts: dict[str, int] = field(default_factory=dict)
    used_ids: set[str] = field(default_factory=set)

    def heading(self, raw: str, top_level: bool) -> tuple[str, str]:
        """Return (display text, id) for a heading's raw text."""
        if top_level:
            text, section_id, _invalid = parse_heading_text(raw)
            if section_id is not None and section_id not in self.used_ids:
                self.used_ids.add(section_id)
                return text, section_id
        else:
            text = raw
        base = slugify(text) or "section"
        count = self.slug_counts.get(base, 0) + 1
        candidate = base if count == 1 else f"{base}-{count}"
        while candidate in self.used_ids or candidate in self.reserved_ids:
            count += 1
            candidate = f"{base}-{count}"
        self.slug_counts[base] = count
        self.used_ids.add(candidate)
        return text, candidate
```

- `render_markdown` builds the context with `reserved_ids=frozenset(s.section_id for s in body_sections(text) if s.section_id)`.
- `_render_blocks(lines, context, top_level=True)` gains the `top_level` parameter. The blockquote branch (line 167) calls `_render_blocks(quoted, context, top_level=False)`.
- The heading branch (lines 149–155) becomes: `raw = HEADING_CLOSE.sub("", heading.group(2) or "").strip()`, then `text, anchor = context.heading(raw, top_level)`, then `<h{level} id="{escape(anchor)}">{_render_inline(text, context)}</h{level}>`.
- A duplicate section ID (second use) falls back to a derived anchor from its display text, and its display text no longer shows the attribute block.
- `_render_table` (line 205) also stops at a line that `HEADING` matches: `while index < len(lines) and lines[index].strip() and "|" in lines[index] and not HEADING.match(lines[index]):`. Without this, `## A | B {#a}` directly under a table becomes a table row, while `body_sections` counts it as a section.
- The footnote anchors keep their `fn-<slug>` and `fnref-<slug>` form. The grammar forbids section IDs that start with `fn-` or `fnref-`, so a section ID never collides with a footnote anchor.

### 4.4 Heading text elsewhere in the site

- `publish_search.search_text` (line 20): before the fence-line removal, replace each heading line from `body_sections(body)` with `"#" * section.level + " " + section.text`, so `search-index.json` holds `Two layers`, not `Two layers {#two-layers}`.
- `publish_render.first_heading` (line 123): return `parse_heading_text(line[2:])[0]` instead of `line[2:].strip()`. This covers the site title (`site_title`) and directory index page titles.

### 4.5 Inbound file (`references/inbound.yaml`)

```yaml
okf_inbound_version: "0.1"            # required; must be the string "0.1"
documents:                            # required list; may be empty
  - title: Q3 platform roadmap deck   # required, non-empty string
    url: https://example.com/deck/q3  # optional string
    visibility: private               # optional; public or private; default private
    cites:                            # required, non-empty list of address strings
      - capture/kafka-capture-log#two-layers
      - capture/kafka-capture-log
```

```python
INBOUND_FILE = "references/inbound.yaml"
INBOUND_VERSION = "0.1"


@dataclass(frozen=True)
class InboundDocument:
    title: str
    url: str  # "" when absent
    visibility: str  # "public" | "private"
    cites: tuple[str, ...]


def load_inbound(bundle_root: Path) -> tuple[tuple[InboundDocument, ...], list[str]]:
    """Return (documents, errors). An absent file gives ((), []). Any error gives ((), errors)."""
```

Error strings (exact; `N` is the 0-based list index):

- `does not parse as YAML` (any `yaml.YAMLError` or `UnicodeDecodeError`)
- `top level must be a mapping`
- `unknown key <key>` (top level; allowed keys are `okf_inbound_version` and `documents`)
- `okf_inbound_version must be the string "0.1"` (missing or wrong)
- `documents must be a list` (missing or not a list)
- `documents[N] must be a mapping`
- `documents[N] has unknown key <key>` (allowed: `title`, `url`, `visibility`, `cites`)
- `documents[N].title must be a non-empty string`
- `documents[N].url must be a string`
- `documents[N].visibility must be public or private`
- `documents[N].cites must be a non-empty list of strings`

Collect every error in document order (top-level errors first), then return `((), errors)`. Unknown keys are reported in sorted order.

### 4.6 Validator findings (`scripts/validate.py`)

All new codes are LINT tier. OKF v0.1 §9 (`references/spec.md` lines 351–371) allows exactly three conformance rules, and section IDs and inbound references are an extension.

| Code | Path | Message |
| --- | --- | --- |
| `L_SECTION_ID_DUPLICATE` | concept file | `section ID <id> is used by <n> headings` |
| `L_SECTION_ID_INVALID` | concept file | `heading "<text>" has invalid section ID "<content>"; use a lowercase letter, then lowercase letters, digits or hyphens, and do not start with fn- or fnref-` |
| `L_INBOUND_INVALID` | `references/inbound.yaml` | one error string from §4.5 |
| `L_INBOUND_UNRESOLVED` | `references/inbound.yaml` | `"<title>" cites <address>, which does not resolve: <reason>` |

- `validate_concept` (line 60) adds both section checks after the link loop, using `body_sections(concept.body)`. Duplicates are reported in first-occurrence order of the ID. Report `L_SECTION_ID_INVALID` when `section.invalid_id is not None` (an empty `{#}` gives `invalid_id == ""`, which must still be reported). `<text>` for the invalid case is the heading's display text from `Section.text`.
- `validate_bundle` (line 87) appends `validate_inbound(bundle_root)` after the walk. `validate_inbound` calls `load_inbound`, reports each error as `L_INBOUND_INVALID`, and otherwise calls `resolve_address` for every cite of every document, in file order, and reports each non-`ok` result as `L_INBOUND_UNRESOLVED` using the resolution's `reason`.
- Consequence, chosen on purpose: the bundle CI template runs `validate.py --strict`, so a stale inbound address fails bundle CI until the bundle or the inbound file is fixed.
- After editing `scripts/validate.py` or `scripts/okf_common.py`, copy the file byte-for-byte to `templates/repo/.okf/scripts/`.

### 4.7 Extraction (`scripts/search.py`)

`search()` (line 180) gains an address branch before the backend dispatch:

```python
if "#" in query and parse_address(query) is not None:
    return address_payload(bundle_root, query)
```

`address_payload` calls `resolve_address`. On `ok` it returns `{"tier": "address", "results": [result]}` where `result` has the keys of `row_to_result` plus `section`: `id` = the address, `path` = `<concept-id>.md`, `type`/`title`/`description` from frontmatter (title falls back to `build_index.concept_title`), `body` = `section_text(...)`, `tokens` = `len(body.split())`, `source` = `"address"`, `rank` = 1, `section` = the section ID. Otherwise it returns `{"tier": "address-unresolved", "results": [], "error": <reason>}`.

- `--budget`, `--limit`, `--profile` and `--backend` do not apply to the address tier.
- `prompt_output` (line 203): for tier `address`, after the existing lines of the one result, add a blank line and the section text. For tier `address-unresolved`, print `tier: address-unresolved` then `error: <reason>`. Other tiers print exactly what they print today.
- `main` returns 2 when the tier is `address-unresolved`, else 0.
- A query with `#` that `parse_address` rejects (for example `C# generics` or `issue#42`) runs the normal search.

### 4.8 Publisher: "Referenced from" and `P_INBOUND_INVALID`

`scripts/publish_model.py`:

- `PublishModel` gains `inbound: tuple[InboundDocument, ...] = ()` after `index_offsets` (line 70), and a method:

```python
@dataclass(frozen=True)
class InboundRef:
    title: str
    url: str
    sections: tuple[str, ...]  # sorted, unique section IDs cited on this concept; empty = whole concept

def referenced_from(self, concept_id: str) -> list[InboundRef]:
```

  It considers only documents with `visibility == "public"`, and only when `concept_id` is public. A cite counts when `parse_address(cite)` gives this concept ID and either has no section or names a section ID present in `body_sections(concept.body)`. A document that matches yields one `InboundRef`. The list is sorted by `(title, url)`.
- `build_model` (line 261) calls `load_inbound(root)`. Each error becomes `Finding("P_INBOUND_INVALID", "references/inbound.yaml", <error>)`, and then `inbound` is `()`.

`scripts/publish.py`:

- `redacted_copies` (line 109) also redacts each inbound document's `title` and `url` with `redact`, adds the fired counts, and puts the redacted documents in the returned model.
- `check_findings` (line 139) adds, for every public document that appears in `referenced_from` of at least one public concept, `_field_findings("references/inbound.yaml", "inbound.title", title, profile)` and the same for `inbound.url`.
- `P_INBOUND_INVALID` findings come from `build_model`, so both `--check` and `--out` print them and exit 2 before writing.

`scripts/publish_render.py` `concept_body` (line 173): after the backlinks block (lines 199–206) and before `</article>`:

```python
refs = model.referenced_from(concept.concept_id)
if refs:
    items = []
    for ref in refs:
        is_web = ref.url.lower().startswith(("http://", "https://")) and safe_href(ref.url)
        label = f'<a href="{escape(ref.url)}">{escape(ref.title)}</a>' if is_web else escape(ref.title)
        if ref.sections:
            label += " (" + ", ".join(f'<a href="#{escape(s)}">{escape(s)}</a>' for s in ref.sections) + ")"
        items.append(f"<li>{label}</li>")
    parts.append('<section class="referenced-from"><h2>Referenced from</h2><ul>' + "".join(items) + "</ul></section>")
```

`scripts/publish_assets/style.css` lines 117–118 add `.referenced-from` to the `.sources, .backlinks` selectors.

Private documents (the default) appear nowhere on the site. The search index never includes inbound documents.

## 5. Repo rules restated for the executor

- Stdlib + PyYAML only; Python 3.10+ syntax (NFR-1). Check with `uv run --no-project --python 3.10 --with pyyaml python -m compileall -q scripts tests`.
- Run tests with `uv run --no-project --python 3.12 --with pyyaml --with pytest python -m pytest -q <files>`. Plain `python3` on the dev machine may lack PyYAML.
- Run `uv run --no-project --python 3.12 --with pyyaml --with pytest bash scripts/selftest.sh` once before `pan done` (the selftest runs `validate.py` through `python3`, which needs PyYAML); CI runs `bash scripts/selftest.sh` and then `python -m pytest -q tests`. Baseline on `d97b469c64`: selftest exits 0 and pytest reports 82 passed.
- Do not import or call Overdeck or `pan` from any script (NFR-5).
- Every edit to `scripts/okf_common.py` or `scripts/validate.py` is copied byte-for-byte to `templates/repo/.okf/scripts/` in the same commit (NFR-3).
- Tests that need a bundle build one under pytest's `tmp_path`, or copy `tests/fixtures/publish_bundle` with `shutil.copytree`. Never edit `tests/fixtures/` (NFR-2 depends on it). No test sleeps or waits on real time.
- Do not edit existing tests; add new test functions or new test files. Existing tests must pass unchanged (NFR-2).
- Do not change `references/spec.md` below its vendoring header. The upstream text is Apache-2.0 and pinned to a commit; `scripts/selftest.sh` greps it.
- Stage files by explicit path. The workspace holds untracked `.claude/` and `.overdeck/` trees, and `.overdeck/config.yaml` there contains live credentials. Never `git add -A`, `git add .` or `git commit -a`.
- Each work item lands as its own commit with an `Item: <id>` trailer.
- Prose in docs: short, plain sentences in active voice.

## 6. Work items

### WI-1 `section-scanner` — heading parsing and sections in `okf_common` (FR-1, FR-2, NFR-3)

Files: `scripts/okf_common.py`, `templates/repo/.okf/scripts/okf_common.py`, `tests/test_sections.py`.

1. Append the §4.1 names to `scripts/okf_common.py`: `FENCE_OPEN`, `HEADING`, `HEADING_CLOSE`, `SECTION_ATTRIBUTE`, `SECTION_ID`, `slugify`, `closes_fence`, `is_valid_section_id`, `parse_heading_text`, `Section`, `body_sections`, `section_text`.
2. Copy the file to `templates/repo/.okf/scripts/okf_common.py`.
3. `tests/test_sections.py` tests:
   - `test_parse_heading_text`: `Two layers {#two-layers}` → `("Two layers", "two-layers", None)`; `T {#x} ##` and `T ## {#x}` → `("T", "x", None)`; `T {#Bad_ID}` → `("T {#Bad_ID}", None, "Bad_ID")`; `T {#fn-x}` → invalid `fn-x`; `T {#}` → `("T {#}", None, "")`; `T \{#x\}` → `("T \{#x\}", None, None)`; `{#x}` → `("", "x", None)`; `C#` → `("C#", None, None)`.
   - `test_body_sections_skips_fences_and_quotes`: a body with a heading inside a ```` ``` ```` fence, inside a `~~~~` fence closed by `~~~~~`, in `> ## Quoted {#q}`, and indented by 4 spaces yields none of them; `   ## Three spaces {#t}` (3 spaces) is a section.
   - `test_section_ranges`: for `# A`, text, `## B {#b}`, text, `### C`, text, `## D`, text, blank lines: `b` spans from its heading to the line before `## D`, includes `### C`, and has no trailing blank line; `D` ends at the last non-blank line.
   - `test_section_text`: returns the raw lines, attribute block included, with one trailing newline.
   - `test_vendored_scripts_match`: for each of `okf_common.py`, `validate.py`, `reindex.py`, `diff_lint.py`, the bytes of `scripts/<f>` equal the bytes of `templates/repo/.okf/scripts/<f>`.

### WI-2 `address-resolution` — `parse_address` and `resolve_address` (FR-8)

Files: `scripts/okf_common.py`, `templates/repo/.okf/scripts/okf_common.py`, `tests/test_sections.py`.

1. Append §4.2 to `scripts/okf_common.py`; copy it to the template.
2. Tests in `tests/test_sections.py`:
   - `test_parse_address`: accepts `a/b`, `a/b#two-layers`; rejects `""`, `/a/b#x`, `a/b.md#x`, `a//b`, `a/../b`, `.hidden/x`, `a/b#`, `a/b#Two`, `a/b#0`, `a b#x`.
   - `test_resolve_address_statuses`: in a `tmp_path` bundle, one case for each row of the §4.2 table, asserting `status` and the exact `reason`; `index` and `log` addresses are `concept-missing`.
   - `test_resolve_address_hint`: a concept with `## Two layers` (no ID) and address `x#two-layers` gives the reason `concept x has no section ID two-layers; heading "Two layers" could take {#two-layers}`.
   - `test_resolve_address_duplicate_takes_first`.

### WI-3 `validate-section-ids` — `L_SECTION_ID_DUPLICATE` and `L_SECTION_ID_INVALID` (FR-6, FR-7, NFR-4)

Files: `scripts/validate.py`, `templates/repo/.okf/scripts/validate.py`, `tests/test_validate_sections.py`.

1. In `validate_concept`, after the link loop, add the two checks of §4.6. Copy the file to the template.
2. `tests/test_validate_sections.py` (run `validate.py` via `subprocess` with `sys.executable`, like `tests/test_publish_cli.py`):
   - `test_duplicate_section_id`: two `{#two-layers}` headings → output contains `LINT L_SECTION_ID_DUPLICATE x.md: section ID two-layers is used by 2 headings`, exit 1; `--strict` exits 2.
   - `test_invalid_section_id`: `## Bad {#Bad_ID}` → `L_SECTION_ID_INVALID`, message as in §4.6; `## Empty {#}` → `L_SECTION_ID_INVALID` with content `""`.
   - `test_sections_in_fences_ignored`: duplicate IDs only inside a code fence → exit 0, `ok - bundle is conformant`.
   - `test_no_line_numbers_in_messages`: every new message matches no `:\d+` pattern.

### WI-4 `inbound-loader` — `load_inbound` (FR-10)

Files: `scripts/okf_common.py`, `templates/repo/.okf/scripts/okf_common.py`, `tests/test_sections.py`.

1. Append §4.5 to `scripts/okf_common.py`; copy it to the template.
2. Tests: `test_load_inbound_absent` (→ `((), [])`); `test_load_inbound_valid` (defaults: url `""`, visibility `private`); `test_load_inbound_errors` with one case per error string of §4.5, asserting the exact string and that documents is `()`.

### WI-5 `validate-inbound` — `L_INBOUND_INVALID` and `L_INBOUND_UNRESOLVED` (FR-11, FR-12)

Files: `scripts/validate.py`, `templates/repo/.okf/scripts/validate.py`, `tests/test_validate_sections.py`.

1. Add `validate_inbound` per §4.6 and call it from `validate_bundle`. Copy the file to the template.
2. Tests:
   - `test_inbound_unresolved_names_document_and_address`: cites `capture/kafka-capture-log#two-layers` after the heading is renamed to `## Layers {#layers}` → `LINT L_INBOUND_UNRESOLVED references/inbound.yaml: "Q3 platform roadmap deck" cites capture/kafka-capture-log#two-layers, which does not resolve: concept capture/kafka-capture-log has no section ID two-layers`.
   - `test_inbound_resolves`: renaming only the heading text of `## Two layers {#two-layers}` keeps exit 0.
   - `test_inbound_missing_concept` and `test_inbound_malformed_address`.
   - `test_inbound_invalid`: `okf_inbound_version: 1` → `L_INBOUND_INVALID … okf_inbound_version must be the string "0.1"`.
   - `test_no_inbound_file_no_findings`.

### WI-6 `renderer-section-anchors` — explicit anchors in `publish_markdown` (FR-3, FR-4, NFR-2)

Files: `scripts/publish_markdown.py`, `tests/test_publish_markdown.py`.

1. Delete the local `FENCE_OPEN`, `HEADING`, `HEADING_CLOSE`, `slugify` and `_closes_fence` definitions and import `FENCE_OPEN, HEADING, HEADING_CLOSE, body_sections, closes_fence, parse_heading_text, slugify` from `okf_common`. Replace every `_closes_fence(` call with `closes_fence(`. Keep `slugify` importable from `publish_markdown` (the import re-exports it).
2. Apply §4.3: `_Context.heading`, `reserved_ids`, `used_ids`, the `top_level` parameter, the heading branch and the table stop.
3. New tests (append; do not edit `test_blocks`):
   - `test_explicit_section_id`: `## Two layers {#two-layers}` → `<h2 id="two-layers">Two layers</h2>`; `## Layers, renamed {#two-layers}` → `<h2 id="two-layers">Layers, renamed</h2>`.
   - `test_section_id_reserved`: `## Intro` then `## Overview {#intro}` → `id="intro-2"` for the first and `id="intro"` for the second.
   - `test_no_duplicate_derived_ids`: `## A`, `## A`, `## A 2` → `a`, `a-2`, `a-2-2`.
   - `test_invalid_and_quoted_attributes_stay_literal`: `## T {#Bad_ID}` shows `T {#Bad_ID}`; `> ## Q {#q}` renders `Q {#q}` with `id="q-q"`.
   - `test_duplicate_section_id_falls_back`: the second `{#x}` heading gets a derived anchor and no attribute text.
   - `test_table_stops_at_heading`: a table followed directly by `## A | B {#a}` renders `<h2 id="a">A | B</h2>` after `</table>`.

### WI-7 `published-heading-text` — no attribute block in search text and titles (FR-5)

Files: `scripts/publish_search.py`, `scripts/publish_render.py`, `tests/test_publish_sections.py`.

1. Apply §4.4 to `search_text` and `first_heading`.
2. `tests/test_publish_sections.py`:
   - `test_search_text_strips_attribute`: `search_text("## Two layers {#two-layers}\n\nBody.")` contains `Two layers` and not `{#`.
   - `test_first_heading_strips_attribute`: `first_heading("# Ops wiki {#top}\n")` == `Ops wiki`.
   - `test_published_anchor_survives_rename`: copy the fixture, add `\n## Two layers {#two-layers}\n\nText.\n` to `rules/no-spoilers.md`, run `publish.py --out`, and find `<h2 id="two-layers">Two layers</h2>` in `rules/no-spoilers.html`; change the heading text to `Layers` and rebuild, and find `<h2 id="two-layers">Layers</h2>`; `search-index.json` contains no `{#`.

### WI-8 `publish-inbound-model` — inbound documents in the publish model (FR-13, FR-14)

Files: `scripts/publish_model.py`, `tests/test_publish_inbound_model.py`.

1. Apply the `publish_model.py` part of §4.8: `InboundRef`, `PublishModel.inbound`, `referenced_from`, and `P_INBOUND_INVALID` findings in `build_model`.
2. Tests in `tests/test_publish_inbound_model.py` (fixture copy under `tmp_path`, plus a `references/inbound.yaml` written by each test): `test_referenced_from_public_documents_only` (a private and a public document cite a public concept; only the public one returns); `test_referenced_from_skips_private_concepts_and_missing_sections`; `test_referenced_from_groups_sections` (two cites of one document → one ref, sections sorted); `test_inbound_invalid_finding` (`build_model` returns a `P_INBOUND_INVALID` finding at `references/inbound.yaml`).

### WI-9 `publish-referenced-from` — render, redact and check "Referenced from" (FR-13, FR-14, NFR-6)

Files: `scripts/publish_render.py`, `scripts/publish.py`, `scripts/publish_assets/style.css`, `tests/test_publish_sections.py`.

1. Apply the `publish.py`, `publish_render.py` and `style.css` parts of §4.8.
2. Tests (CLI via `subprocess`, fixture copy). `--check` scans only documents that appear on a page, so every test document cites `rules/no-spoilers` (a public fixture concept) unless the test also appends the cited section heading to the copy's `rules/no-spoilers.md` itself:
   - `test_referenced_from_rendered`: the test appends `\n## Two layers {#two-layers}\n\nText.\n` to the copy's `rules/no-spoilers.md` and writes `references/inbound.yaml` with a public document with url `https://example.com/deck` citing `rules/no-spoilers#two-layers` → the page has `<section class="referenced-from"><h2>Referenced from</h2>` with `<a href="https://example.com/deck">` and `<a href="#two-layers">two-layers</a>`.
   - `test_private_document_never_published`: a document without `visibility` → its title appears in no file under `--out`.
   - `test_unsafe_url_renders_text`: url `javascript:alert(1)` and url `/relative` → title as text, no `<a` for it.
   - `test_inbound_redaction`: a public document titled `Notes from /home/alice` → `--check` exits 2 with `P_REDACTION references/inbound.yaml: rule home-path-unix matches published text (field inbound.title)` and does not print `alice`; `--out` writes `Notes from ~`.
   - `test_inbound_invalid_stops_publish`: `okf_inbound_version: 2` → both modes exit 2 with `P_INBOUND_INVALID`, and `--out` writes nothing.
   - `test_referenced_from_deterministic`: two `--out` runs produce byte-identical files.

### WI-10 `extract-section-address` — `/okf extract` returns one section (FR-9)

Files: `scripts/search.py`, `tests/test_search_address.py`.

1. Apply §4.7.
2. `tests/test_search_address.py` (call `search.main([...])` with `capsys`, on a `tmp_path` bundle; no `.okf-index` is needed for the address tier):
   - `test_address_prompt_output`: `main(["capture/kafka-capture-log#two-layers", "--bundle", B])` returns 0 and prints `tier: address`, `## capture/kafka-capture-log#two-layers`, `citation: capture/kafka-capture-log.md`, the section's own text, and not the text of the next sibling section.
   - `test_address_json`: `--format json` has `tier` `address`, one result with `section` `two-layers` and `source` `address`.
   - `test_address_unresolved_exit_2`: a missing section returns 2 and prints `tier: address-unresolved` and `error: concept capture/kafka-capture-log has no section ID missing`.
   - `test_hash_query_that_is_not_an_address_searches`: `parse_address("C# generics") is None`, and `search()` for it does not return an `address` tier (use `--backend builtin`).

### WI-11 `sections-reference-doc` — normative extension doc and spec note (FR-15)

Files: `references/sections.md`, `references/spec.md`.

1. Write `references/sections.md` with these sections, taking every rule and string from this PRD (§1, §4.1–§4.8): `# OKF Section IDs and Addresses (extension)`; status (a local extension of OKF v0.1, not part of the spec; proposed upstream later); `## Section IDs` (syntax, grammar, top-level rule, invalid and escaped blocks, closing hashes, duplicates); `## Sections` (range rule); `## Derived anchors` (informative: the renderer's slug and suffix rule, never addressable); `## Addresses` (grammar and resolution table with reason strings); `## Inbound references` (`references/inbound.yaml` schema and defaults); `## Checks` (the four LINT codes and `P_INBOUND_INVALID`); `## Tools` (extract, validate, publish behaviour, one line each); `## For other renderers` (what a viewer such as eltmon/overdeck#6566 must do to match: honour explicit IDs, reserve them before derived anchors, copy addresses in this format).
   Also add, under the status text: `Bundles created before this extension run older vendored scripts in .okf/scripts/; copy the current okf_common.py and validate.py from the skill into the bundle, or its CI will not check section IDs or references/inbound.yaml.`
2. In `references/spec.md`, add one paragraph to the vendoring header, after the `Attribution:` line and before the first `---`: `Local extension: this skill adds optional section IDs (\`## Heading {#section-id}\`), the \`concept-id#section-id\` address format and \`references/inbound.yaml\`. They are not part of OKF v0.1. See [sections.md](sections.md).` Change nothing below the first `---`.

### WI-12 `skill-docs-sections` — SKILL.md, lint prompt and usage guide (FR-15)

Files: `SKILL.md`, `references/lint-prompt.md`, `docs/USAGE.md`.

1. `SKILL.md`:
   - `## \`/okf author …\``: add a bullet: `Give a heading an explicit section ID ({#section-id}) when something outside the bundle cites it, and never change or remove an existing section ID; see references/sections.md.`
   - `## \`/okf extract …\``: add a bullet: `When the query is an address (concept-id#section-id), extract returns only that section and exits 2 with a reason when it does not resolve.`
   - `## \`/okf validate …\``: add a bullet: `Section ID and inbound reference checks (L_SECTION_ID_*, L_INBOUND_*) are LINT findings; see references/conformance.md and references/sections.md.`
   - `## \`/okf publish …\``: add a bullet: `Headings with a section ID keep that anchor when their text changes. Public documents in references/inbound.yaml appear in a "Referenced from" list.`
   - Reading Rules item 4 becomes: `cite concept IDs for every project-specific claim, or a section address (concept-id#section-id) when one section supports it.`
   - `## Guardrails`: after the bullet `Preserve unknown frontmatter keys when editing concepts.`, add `Preserve existing section IDs ({#section-id} on headings) when editing concepts in any command; never rename or drop one.`
   - Do not change the command table (no new command), so the README drift check in `scripts/selftest.sh` still passes.
2. `references/lint-prompt.md` Patrol: add `- Unpinned citations: headings that inbound references or other concepts cite by a derived anchor; suggest an explicit {#section-id}. The L_INBOUND_UNRESOLVED hint names such headings.` Output categories add `unpinned`.
3. `docs/USAGE.md` `/okf extract` section: add the example `/okf extract "capture/kafka-capture-log#two-layers"` and the bullet `An address query returns only that section.`

### WI-13 `publish-and-conformance-docs` — publish and conformance references (FR-15)

Files: `references/publish.md`, `references/conformance.md`.

1. `references/conformance.md` `## LINT Codes`: add the four codes of §4.6, one line each, in the same `- \`CODE\`: …` style.
2. `references/publish.md`:
   - `## Links`: after the table, add: `A #fragment is kept as written. A heading with a section ID ({#section-id}) renders with that ID as its anchor, so the fragment survives a change to the heading text. Other headings get derived anchors; see references/sections.md.`
   - `## Concept pages`: add "Referenced from" to the list of what a page shows, and a paragraph: only `visibility: public` documents in `references/inbound.yaml` are listed; their title and URL are redacted and scanned by `--check`; only http and https URLs become links.
   - Findings table: add `P_INBOUND_INVALID` (both modes): `references/inbound.yaml` is invalid.
   - `## What is never published`: add `Inbound documents that are not visibility: public.`

## 7. Acceptance criteria (map 1:1 to work items)

- **AC-1 (WI-1).** `tests/test_sections.py` heading, section and vendored-copy tests pass; `diff` of each vendored file against `scripts/` is empty.
- **AC-2 (WI-2).** `parse_address`/`resolve_address` tests pass with the exact reason strings of §4.2.
- **AC-3 (WI-3).** Duplicate IDs produce `L_SECTION_ID_DUPLICATE` with exit 1 (2 with `--strict`); invalid IDs produce `L_SECTION_ID_INVALID`. (Issue acceptance bullet 2.)
- **AC-4 (WI-4).** `load_inbound` tests pass for every error string.
- **AC-5 (WI-5).** A stale address produces a warning naming the document title and the address. (Issue acceptance bullet 3.)
- **AC-6 (WI-6).** `{#id}` headings render with that `id`, the text change keeps it, and every existing test in `tests/test_publish_markdown.py` passes unchanged.
- **AC-7 (WI-7).** The CLI rebuild after a heading rename keeps `id="two-layers"`; no `{#` in `search-index.json`. (Issue acceptance bullet 1.)
- **AC-8 (WI-8).** `referenced_from` returns public documents only, grouped and sorted.
- **AC-9 (WI-9).** "Referenced from" renders, private documents never appear, unsafe URLs are text, redaction and `--check` cover inbound fields, and an invalid file stops both modes.
- **AC-10 (WI-10).** An address query prints only that section; an unresolved one exits 2 with its reason.
- **AC-11 (WI-11).** `references/sections.md` exists with the nine headings of WI-11; `references/spec.md` header names `sections.md` and the text below its first `---` is unchanged (`git diff` touches only header lines); the uv-wrapped `bash scripts/selftest.sh` exits 0. (Issue acceptance bullet 4.)
- **AC-12 (WI-12).** `grep -n 'concept-id#section-id' SKILL.md docs/USAGE.md` matches in both files; SKILL.md Guardrails contains `Preserve existing section IDs`; `grep -n 'Unpinned citations' references/lint-prompt.md` matches. (Issue acceptance bullet 5, SKILL.md part.)
- **AC-13 (WI-13).** `grep -n 'L_INBOUND_UNRESOLVED' references/conformance.md` and `grep -n 'P_INBOUND_INVALID' references/publish.md` match, and `references/publish.md` names `sections.md`. (Issue acceptance bullet 5, publish and conformance part.)

## 8. Non-goals

- Filing the upstream proposal to GoogleCloudPlatform/open-knowledge-format. That is an operator decision after this ships; `references/sections.md` is written so it can be proposed as is.
- The Overdeck viewer change (eltmon/overdeck#6566).
- Resolving addresses against derived anchors. Only explicit section IDs are addressable.
- Checking `#fragment`s on links between concepts in the same bundle.
- Section IDs on headings inside blockquotes, lists or setext (`===`/`---` underline) headings; Pandoc-style attribute blocks with classes or key-value pairs (`{#id .class}`).
- Rewriting existing headings in any bundle to add IDs, or a migration script.
- A new `/okf` command or a separate sections script.
- Changing the build_index FTS body, BM25 ranking or the non-address extract output (OKF-3 owns retrieval).
- Listing inbound documents in `search-index.json`.
- Modifying the vendored OKF v0.1 text below the header of `references/spec.md`.

## 9. Planning Q&A

This plan ran in `pan plan --auto` mode, so no questions were asked. The defaults chosen in place of questions are recorded in the xBRIEF `plan.autoDecisions[]` and summarized here:

1. **Only explicit IDs are addressable.** The viewer in another codebase can match a written `{#id}` exactly; matching a slug algorithm across two codebases invites drift.
2. **All new validate findings are LINT tier.** OKF v0.1 §9 permits only three conformance rules. Under `--strict`, a stale inbound address therefore fails bundle CI, which is the point of the file.
3. **The inbound file is `references/inbound.yaml`.** The issue's acceptance names that path.
4. **The section ID grammar is `^(?!fn-|fnref-)[a-z][a-z0-9-]*$`.** A leading letter keeps addresses distinct from embedding record IDs such as `tables/orders#0` (`references/okf-embeddings.md`), and the prefix rule keeps them distinct from footnote anchors.
5. **"Referenced from" is fail-closed.** Documents are private unless `visibility: public`; titles and URLs go through redaction and `--check`; an invalid inbound file stops publishing.
6. **Extraction uses the existing `/okf extract`**, detecting an address query, rather than a new command.
7. **"Lint can suggest IDs" is a hint inside `L_INBOUND_UNRESOLVED`** plus a lint-prompt patrol line, not a new script.
