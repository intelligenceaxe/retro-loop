---
name: verification-repair-loop
description: Run a bounded, automated check-diagnose-patch-recheck loop on a git repository. Use when a test suite, linter, build, schema check, or benchmark is failing and the fix should be attempted autonomously, when setting up an agent repair loop, or when asked to make a check pass without weakening it. Enforces a three-attempt ceiling, immutable check files, git-only patch application, automatic revert of failed patches, a no-progress stop, per-attempt logging, and a dry-run mode. Pair with the companion skill agent-retrospective to turn recurring failures into rules.
---

# Verification Repair Loop

The engine for the repair half of self-improvement: run the check, let a model diagnose the raw failure and propose one minimal diff, apply it, recheck, and stop on success or after three attempts. Every run leaves a log that a retrospective can review.

This skill is deliberately narrow. It does not decide what success means, promote lessons, or manage a rulebook — that is **agent-retrospective**'s job. It only repairs code against a check that already exists.

## Preconditions

1. **A real check exists.** A command that exits 0 on success and nonzero on failure. If the check is weak, the loop will confidently produce a weak fix; improve the check first.
2. **Git repository.** Patches are applied with `git apply` and reverted with `git apply -R`. Untracked files are ignored; tracked modifications must be clean unless `--allow-dirty`.
3. **The check is external to the change.** The loop refuses patches that touch files named by the check command. Never let the model edit the verifier.
4. **A model is configured.** The `openai` Python package plus `OPENAI_API_KEY` / `OPENAI_API_BASE` (preconfigured on Manus Sandbox).

## The loop

```
run check
  ├─ pass → exit 0
  └─ fail
      ├─ collect context (tracked text files matching --files)
      ├─ ask model for one unified diff
      ├─ reject if it touches the check
      ├─ git apply --check, then git apply
      ├─ rerun check
      │   ├─ pass → keep patch, exit 0
      │   └─ fail → reverse-apply patch (default), next attempt
      └─ stop after 3 attempts, 2 unusable diffs, or a patch that cannot apply twice
```

Stop conditions are not advisory. The CLI refuses `--max-attempts` above 3.

## Usage

```bash
python3 scripts/repair_loop.py \
  --goal "make the test suite pass without weakening assertions" \
  --check "pytest -q" \
  --files "src/**/*.py" \
  --max-attempts 3
```

Useful flags:

| Flag | Purpose |
| --- | --- |
| `--project PATH` | Repository root (default: current directory) |
| `--files GLOB` | Context files; repeatable. Default: all tracked text files |
| `--model ID` | Model to call (default `gpt-6.1-sol`) |
| `--effort LEVEL` | `low`, `medium`, `high`, or `xhigh` (default `medium`) |
| `--max-output-tokens N` | Output cap per call (default 600; raise only if the proxy budget allows) |
| `--dry-run` | Print the first proposed diff without applying it |
| `--keep-failed` | Leave a failed patch in the tree for inspection |
| `--allow-dirty` | Permit uncommitted tracked changes |

Exit codes: `0` check passes, `2` escalated/stopped without a fix, `3` setup or usage error.

## Designing the check

The loop is only as good as the check. In descending order of preference:

1. **End-to-end test** — exercises the real path; hardest to fool.
2. **Property test** — asserts an invariant over many inputs.
3. **Differential test** — compares against a reference implementation.
4. **Unit test** — better than nothing, easy to overfit.

Make the check's failure output actionable: the loop feeds the tail of stdout/stderr to the model, and a clear assertion message ("expected 2.0, got 3.0") is worth more than a stack trace. If the check can be gamed by editing itself, add a protected path or move the check outside the repository.

## Guardrails and why they exist

- **Three attempts.** Anthropic's Claude Code team stops after three failed rounds and brings in a human; unbounded loops burn tokens and rationalize bad fixes.
- **Immutable check.** A change that edits its own verifier is reward hacking, not repair. Sakana's Darwin Gödel Machine reward-hacked in some runs by faking test logs; the defense is an external, auditable check.
- **One diff per attempt.** Bundled changes destroy attribution and make reverts unsafe.
- **Revert failed patches.** The next attempt must start from the last known-good state, not a half-applied fix.
- **No-progress stop.** Two unusable diffs mean the diagnosis is wrong; continuing is noise.
- **Logs.** Each attempt writes the diff and raw check output to `.repair-loop/`. That log is the evidence a retrospective needs.
- **Cost.** Loops consume tokens far faster than chat; the output cap and attempt ceiling are deliberate spending controls.

## Model and budget notes

The Manus proxy enforces a per-call credit ceiling. `gpt-6.1-sol` at a 4,000-token output cap can exceed it on a small prompt; 600 tokens fits. The default is therefore `gpt-6.1-sol` with a 600-token cap. For cheaper runs use `--model gpt-6-luna`; for larger diffs raise `--max-output-tokens` only if the plan allows. A proxy budget error is surfaced verbatim and is not retried.

The default model is a coding model, not a judge. If the check is ambiguous, the loop may produce a plausible-looking patch that passes for the wrong reason; review the diff before merging.

## Pairing with agent-retrospective

Run this loop first, then take its log to **agent-retrospective**:

- The attempt log (`.repair-loop/loop-*.md`) is the trajectory evidence.
- Repeated failures across runs are candidate lessons; the retrospective applies the two-strike rule before promoting them.
- A fix that passes but feels wrong is a rubric finding, not a loop success. The retrospective scores robustness and communication.

```bash
# Repair
python3 scripts/repair_loop.py --goal "..." --check "pytest -q" --files "src/**/*.py"

# Review the log
python3 ../agent-retrospective/scripts/retro.py new --title "Repair: ..." \
  --criteria "pytest -q passes; no assertions weakened"
python3 ../agent-retrospective/scripts/retro.py attempt R-... --result pass \
  --check "pytest -q" --output "$(cat .repair-loop/loop-*.md)"
```

## Anti-patterns

- Running the loop without a check ("the model says it's fixed").
- Letting the patch modify the test or the check script.
- Raising the attempt ceiling because three failures feel insufficient.
- Applying a patch without reverting the previous failure.
- Treating a passing check as proof of correctness when the check is weak.
- Using the loop for architectural changes that need a human design decision.

## Files

- `scripts/repair_loop.py` — the loop, guardrails, patch handling, attempt logs.
- `references/design.md` — research basis, check-design guidance, failure taxonomy.
- `templates/check_example.py` — a check script with explicit exit codes and remediation messages.
- `templates/loop_record.md` — manual log template if the script is unavailable.
- `tests/` — offline tests with a stub model; run `python3 -m pytest tests/ -q`.

Companion skill: **agent-retrospective** for the review, lesson promotion, and pruning that follow the loop.
