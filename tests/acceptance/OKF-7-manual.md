# Manual acceptance: /okf query --file on karpathy_demo

Date: 2026-12-14
Playbooks tested at commit: `69a6d5fb7aad15d4a124a4ebefcc2c06fbeaa65e`

Each harness was given a fresh git copy of `tests/fixtures/karpathy_demo` and a brief
pointing at absolute paths for `references/ops/query.md`, `references/ops/lint.md` and
`scripts/okf.py` on this branch, run with `pan worker run --issue OKF-7 --harness <id> ... --stop-after-report`.
Part 1: `/okf query "How does the wiki grow when answers become pages?" --file`.
Part 2: `/okf lint` (semantic pass).

## Claude Code

- Worker exit: 0 (report: done).
- `answers/how-does-the-wiki-grow-when-answers-become-pages.md` written: yes.
- `okf.py validate` exit: 0 (`ok - bundle is conformant`).
- `okf.py lint --json` findings with `path` under `answers/`: none.
- `log.md` entry: `* **Query**: "How does the wiki grow when answers become pages?" → filed [answers/how-does-the-wiki-grow-when-answers-become-pages](/answers/how-does-the-wiki-grow-when-answers-become-pages.md)`.
- Commit trailer: `git log -1 --format=%B` contains `Okf-Op: query`.
- `git status --porcelain` after the lint pass: empty (clean).
- Semantic lint report: used the checklist ids (stale-claim, orphan, missing-page, missing-cross-reference, data-gap, suggested-question, suggested-source), reported `not read: budget: none`, and wrote no file.

All evidence above was re-verified independently against the worker's bundle copy, not taken only from its self-report.

## Codex

- Worker exit: 4 (report: failed), model `claude-opus-5-5` (`roles.worker.model`).
- First attempt (worker `agent-okf-7-worker-2`) could not even start a turn: Codex rejected the thread with `model_not_found` — `"The 'claude-opus-5-5' model is not supported when using Codex with a ChatGPT account."` This is an Overdeck routing bug (`pan worker run --harness codex` without `--model` inherits `roles.worker.model`, which is a Claude model id Codex's ChatGPT-account provider cannot serve); tracked separately by the Flywheel.
- Retried with `--model gpt-6-sol`. That run completed Part 1 and Part 2:
  - `answers/how-does-the-wiki-grow-when-answers-become-pages.md` written: yes.
  - `okf.py validate` exit: 0 (`ok - bundle is conformant`), reported by the worker and independently re-run.
  - `okf.py lint --json` findings with `path` under `answers/`: none (independently re-run).
  - `log.md` entry: `* **Query**: "How does the wiki grow when answers become pages?" → filed [answers/how-does-the-wiki-grow-when-answers-become-pages](/answers/how-does-the-wiki-grow-when-answers-become-pages.md)` (independently confirmed).
  - Commit trailer: **not present**. `okf.py commit query` failed: `ERROR E_COMMIT_FAILED .: git add failed: fatal: Unable to create '.../.git/index.lock': Read-only file system`. This is Codex's own execution sandbox denying writes under `.git`, not a defect in `references/ops/query.md`: the same `git add`/`git commit` sequence succeeds from an unsandboxed shell on the identical copy.
  - `git status --porcelain` after the run: not clean (the Answer, `answers/index.md`, `index.md` and `log.md` are modified/untracked, uncommitted, because the finish sequence could not complete its last step).
  - Semantic lint report: used the checklist ids correctly (orphan, missing-cross-reference, data-gap, suggested-question, suggested-source, voice), reported `not read: budget: none`, and wrote no file.

Codex can run both playbooks and writes a conformant, correctly-cited Answer; the one blocked step (the git commit inside the finish sequence) is a sandbox limitation of this harness as currently wired into Overdeck's worker runner, not a query- or lint-playbook wording problem.

## Pi

not run: `pan worker run --harness pi` is refused by this Overdeck build — `Unknown --harness pi; expected one of claude-code, codex, acp, kimi-code, opencode, muse, prime-agent, grok, antigravity.` (exit 1). `--harness ohmypi` is refused the same way, and `--harness acp` (the Agent Client Protocol harness Pi implements) is refused for any non-Kimi model (`ACP currently supports the Kimi provider only`). `pan doctor` shows Pi Coding Agent v1.10.0 installed and its extension bundles present, and `pi` is a valid harness id for `pan plan` and `pan strike`; `pan worker run`'s harness allowlist is simply missing it. This is a gap in Overdeck's own worker tooling, not something `references/ops/query.md` or `references/ops/lint.md` can work around.
