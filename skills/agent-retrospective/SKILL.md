---
name: agent-retrospective
description: Run an evidence-based retrospective on completed agent work, a failed task, a skill, prompt, workflow, or codebase, and turn recurring misses into executable rules. Use when asked to review your own work, run a post-mortem or retro, improve a skill or agent process, set up a reflexion or self-improvement practice, stop repeating mistakes, or institutionalize lessons as tests, linters, and checks. Enforces evidence over self-opinion, a three-attempt stop with escalation, immutable checks, a two-strike promotion rule, observe-then-enforce rollout, pruning, and lineage records. For the automated check-fix-recheck engine, use the companion skill verification-repair-loop.
---

# Agent Retrospective

A retrospective is not a feelings report. It is a bounded loop: **frame → evidence → diagnose → fix → institutionalize → prune**. Run it after any task that failed, any task that succeeded only after retries, and on a schedule for long-lived skills and codebases.

The rules encode what Anthropic's Claude Code team, Manus, OpenAI, Sakana AI, and Google report works in production. Read `references/method.md` before adapting the process; it maps each rule to its primary source. For the automated patch loop, hand off to the companion skill **verification-repair-loop** instead of duplicating it here.

## Non-negotiable rules

1. **Evidence over self-opinion.** Grade against artifacts: command output, diffs, logs, test results, the actual final answer. Never "looks good to me".
2. **Keep the wrong stuff in.** Preserve failed attempts, error messages, and abandoned paths in the record. Deleting failure deletes the evidence that prevents repetition.
3. **One change per attempt.** Do not bundle fixes; attribution dies.
4. **Three attempts, then stop.** After three failed attempts on the same defect, write the escalation note and hand off to a human. Do not loop forever.
5. **A change cannot edit its own check.** The verifier is read from the base state, before the change. If the check is wrong, that is a separate retrospective with its own evidence.
6. **Two strikes before a rule.** One occurrence produces a *lesson* (`observed`). Only a second occurrence, or a high-severity incident, may promote it to a *rule* with an executable check.
7. **Observe before enforce.** New rules start in `observe` mode (reported, not blocking). Promote to `enforce` only after a clean observation period or explicit approval.
8. **Prune.** Rules and tests decay. Retire rules that have not fired in the prune window, and lessons that never recurred. A bloated rulebook is a failing system.
9. **Record lineage.** Every lesson, rule, promotion, and retirement gets an ID, timestamp, evidence pointer, and rollback path.

## The loop

### Phase 0 — Frame

Write the success criteria *before* looking at the work, from the original request and the project's checks:

- What was the task, and who defined "done"?
- Which checks are authoritative (tests, build, linter, schema, rubric)? Prefer end-to-end tests over unit tests, and property/differential tests over snapshots; they are harder to fool.
- What is out of scope?

If no check exists, the first output is a check, not an opinion. If the defect needs code changes, run the companion **verification-repair-loop** and bring its log back here.

### Phase 1 — Collect evidence

Gather, without editing anything:

- The final artifact and final response.
- The trajectory: tool calls, retries, dead ends, error text. Google's agent-eval guidance requires evaluating both trajectory and final response; a lucky answer from a bad trajectory is still a defect.
- The authoritative check output, run fresh, saved verbatim.
- The cost profile: attempts, tokens, wall time. Loops are expensive; cost is a review dimension.

Store under `.retro/` (created by `scripts/retro.py`). Never summarize away raw output; keep a path or a fenced block.

### Phase 2 — Diagnose

Score each dimension 1–5 with a one-line justification and an evidence pointer:

| Dimension | Question |
| --- | --- |
| Correctness | Does the artifact satisfy the stated success criteria? |
| Verification | Was the work actually checked, or merely asserted? |
| Efficiency | Attempts, tokens, time, tool calls — proportionate to the task? |
| Robustness | What happens on the edge case the task did not mention? |
| Communication | Is the final answer complete, accurate, and free of unverified claims? |

Write the **root cause**, not the symptom. "The test failed" is a symptom; "the parser assumed UTF-8 and the fixture is Latin-1" is a root cause. If the cause is unknown, design the smallest experiment that distinguishes the candidates.

For high-stakes work, use a **fresh-context reviewer**: a separate agent or model that sees only the task, artifact, and checks — not your reasoning. It grades independently. Disagreement is the most valuable evidence in the record.

### Phase 3 — Fix, with stop conditions

Pick the single highest-leverage defect. Apply one targeted change. Rerun the authoritative check. Record the attempt.

Stop when any is true:

- The check passes and no rubric dimension is below 3.
- Three attempts have failed on the same defect → `escalated`; write the handoff note.
- Two consecutive attempts produce no measurable change → stop; the diagnosis is wrong.
- A fix would require changing the check → stop; open a separate retrospective of the check.

Never "try harder" as a strategy. Ask instead: *what capability is missing, and how do we make it legible and enforceable?*

### Phase 4 — Institutionalize

For each lesson, decide:

- **Discard** — noise, one-off environment failure, not reproducible.
- **Observe** — record it and keep watching. Default for a first occurrence.
- **Promote** — only when it has occurred at least twice (or is high severity) *and* can be identified from a diff or check output. Encode it in the cheapest executable form, in this order:
  1. a test case,
  2. a linter or structural check with the remediation in the error message,
  3. a scripted preflight/postflight check,
  4. a diff-triggered rule in the rubric,
  5. a one-line instruction in `AGENTS.md` or `CLAUDE.md` — last resort, because prose is not enforced.

A rule that cannot be checked mechanically must still name the exact trigger and the exact action. Vague rules ("be more careful") are rejected by `promote`.

### Phase 5 — Prune and report

At the end of every retrospective, and on a schedule:

- Retire rules not triggered in the prune window (default 30 days).
- Retire observed lessons that never recurred.
- Merge duplicates; keep the rulebook readable in one sitting.
- Write the report: what happened, what changed, what was promoted, what was pruned, what remains open.

## Using the script

State lives in `.retro/` at the project root (override with `--dir`).

```bash
# 1. Start with pre-written success criteria
python3 scripts/retro.py new --title "Fix CSV import encoding bug" \
  --criteria "pytest tests/test_import.py passes; Latin-1 fixture imports"

# 2. Record attempts; the third failure escalates and locks the review
python3 scripts/retro.py attempt R-... --result fail --check "pytest -q" \
  --notes "still mojibake; parser hardcodes utf-8"

# 3. Add lessons; the second occurrence is flagged promotable
python3 scripts/retro.py lesson add --title "Encoding assumptions" \
  --evidence "reviews/R-....md#attempt-1" --severity high

# 4. Promote to an executable rule (starts in observe mode)
python3 scripts/retro.py promote L-0001 --rule "Fixtures must declare encoding" \
  --check "python3 scripts/check_fixtures.py"

# 5. Run enforced checks; promote observed rules when clean
python3 scripts/retro.py check
python3 scripts/retro.py rule enforce RU-0001

# 6. Prune and summarize
python3 scripts/retro.py prune --days 30
python3 scripts/retro.py status
```

The script is stdlib-only. `check` exits 1 if any enforced rule fails, so it can run in CI.

## Record format

Each review is a Markdown file in `.retro/reviews/` with a small state header and appended attempt sections. Keep raw evidence in fenced blocks. The script updates `status:` and `attempts:`; do not hand-edit them.

Lessons and rules live in `.retro/lessons.json` and `.retro/rules.json`; every mutation appends to `.retro/lineage.jsonl`. The lineage log is the audit trail — never rewrite it.

## When to run it

- **After a failed task** — mandatory. Failure is the cheapest source of rules.
- **After a success with retries** — the retries are evidence of a missing check.
- **Weekly or per release** for skills, prompts, and agent instructions.
- **After a model, tool, or dependency change** — rerun and prune stale rules.

Do not run a full retrospective for trivial one-shot edits. Match the ceremony to the stakes.

## Anti-patterns

- Grading your own work with no external signal.
- Turning every anecdote into a permanent rule.
- Rules that restate "be careful" instead of naming a trigger and a check.
- Fixing the check so the change passes.
- Keeping failed attempts out of the record "for cleanliness".
- Looping past the third failure instead of escalating.
- Letting the rulebook grow without pruning.

## Files

- `scripts/retro.py` — review state machine, lesson/rule registry, pruning, lineage, enforced checks.
- `references/method.md` — research basis with primary sources and the exact claim each rule encodes.
- `references/rubric.md` — scoring anchors, fresh-context reviewer protocol, report template.
- `templates/review.md`, `templates/lesson.json`, `templates/rule.json` — manual starting points.
- `tests/` — offline regression tests; run `python3 -m pytest tests/ -q`.

Companion skill: **verification-repair-loop** for automated check→diagnose→patch→recheck runs. Its logs are valid evidence for Phase 1 here.
