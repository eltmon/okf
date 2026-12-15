# Manual acceptance: the whole loop from SKILL.md alone

Date: 2026-12-14
SKILL.md tested at commit: `8fd6ee0c5b1f976f6eef23097cc5068e28c20bd8`

A fresh agent in each harness got the brief in PRD OKF-9 WI-10 and nothing else. The brief names this branch's `SKILL.md` by absolute path and asks for `init`, `ingest --batch`, `query --file`, `lint` and `verify`. Each agent started in its own directory `D` = `.overdeck/acceptance/<harness>`, which held the code repository `acme/` and a copy of `tests/acceptance/stub/article.md`.

The results below come from running `okf.py validate`, `review` and `lint`, `git log` and `git status` on each bundle after its run, not from the agents' reports. No run needed a change to SKILL.md or a playbook, and each passed on its first attempt.

| Check | Claude Code | Codex | Pi |
| --- | --- | --- | --- |
| `okf.py validate` exit | 0 | 0 | 0 |
| Source `references/article.md` outcome | `ok` | `ok` | `ok` |
| Concept that cites it | `payroll/hours-rounding.md` | `payroll/hour-rounding.md` | `payroll-hours-rounding.md` |
| Answer | `answers/how-are-payroll-hours-rounded.md` | `answers/how-are-payroll-hours-rounded.md` | `answers/how-are-payroll-hours-rounded.md` |
| Agent-written drafts left in `okf.py review` | none | none | none |
| `Okf-Op` trailers, oldest first | `ingest`, `query`, `verify` | `ingest`, `query`, `verify` | `ingest`, `query`, `verify` |
| `git status --porcelain` | empty | empty | empty |
| `okf.py lint` findings | 4 `L_ORPHAN` on scaffold pages | 4 `L_ORPHAN` on scaffold pages | 4 `L_ORPHAN` on scaffold pages |

In every bundle `okf.py review` still lists `overview`. That is the draft placeholder `okf.py init` writes, not a page the agent wrote.

## Claude Code

- Version: Claude Code 2.1.347. Model: `claude-opus-5-5`.
- Command: `pan worker run --issue OKF-9 --harness claude-code --cwd <D> --brief <D>/brief.md --stop-after-report` (exit 0, report: done).
- `generated.by`: `claude-code/claude-opus-5-5`.
- What went wrong: the first `doctor` call failed, see "Found in all three runs".

## Codex

- Version: codex-cli 0.177.4. Model: `gpt-6-sol`.
- Command: `pan worker run --issue OKF-9 --harness codex --model gpt-6-sol --cwd <D> --brief <D>/brief.md --stop-after-report` (exit 0, report: done).
- The commits succeeded. In the OKF-7 run, Codex started inside the bundle and its sandbox refused `.git` writes; here it started in the directory that holds both repositories, as `references/hosts/codex.md` says.
- What went wrong: the first `doctor` call failed, see below. `generated.by` is `codex/gpt-6`, not `codex/gpt-6-sol`: the agent wrote a shortened name for its model.

## Pi

- Version: Pi 1.10.0. Model: `openai-codex/gpt-6-sol`.
- Command, in `D`: `tmux -L okf9 new-session -d -s pi 'pi --no-skills --no-extensions --approve --model openai-codex/gpt-6-sol "$(cat brief.md)"'`. `pan worker run` has no `pi` harness.
- `generated.by`: `pi/gpt-6-sol`.
- What went wrong: the first `doctor` call failed, see below. Before it switched interpreter, Pi also ran `pip install --target ./_deps PyYAML` in `D` without asking.

## Found in all three runs

- **`python3` without PyYAML.** The first `python3` on this machine's PATH is Homebrew's 3.14, which has no PyYAML. `okf.py doctor` then exits 1 with a `ModuleNotFoundError: No module named 'yaml'` traceback and does not say what to install. Each agent recovered by using the system Python 3.12.
- **`log.md` dates use two clocks.** `okf.py log` uses the local date and `okf.py verify` uses the UTC date, so the Verify entry is under 2026-12-15 and the entries made minutes earlier are under 2026-12-14.

Neither comes from the text of SKILL.md, and neither stopped a run, so this change does not fix them.

## Limits of these runs

The brief says a person has read the drafts before any draft exists. The `human:tester` entries therefore show that `okf.py verify` works, not that a person reviewed those pages.
