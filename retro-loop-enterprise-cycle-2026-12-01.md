# The Retro-Loop — Cortana's Enterprise Improvement Cycle

Version 1.0 · 2026-12-01 · Home: `~/workspace/system/retro-loop/` · Repo: `intelligenceaxe/retro-loop`

The **retro-loop** is the combined autonomous improvement cycle built from two
skills — **verification-repair-loop** (the hands: bounded execution) and
**agent-retrospective** (the memory: learning and governance) — with Cortana's
enterprise additions integrated into the cycle itself, not bolted on after it.
Source design: `COMPLEMENTARY_WORKFLOW.pdf` v1.0 (2026-11-30). Directive:
Jamie, 2026-12-01 ~00:49 EST ("apply your enterprise view additions first");
naming: Jamie, 2026-12-01 ~00:49 EST (the combined cycle is the "retro-loop";
the two skills keep their own names).

## 0. Provenance and an honest gap

The two skills were ingested 2026-11-30 from the Drive model-skills-drop as
`skills/<name>/SKILL.md` in memjar/cortana (commit e83f3bb2, branch
`cortana/skills-ingestion-drive-rewire-2026-11-30`, still in review with
Ghost — board D7 — at build time). **Only the SKILL.md files landed.** The
scripts both skills describe (`scripts/repair_loop.py`, `scripts/retro.py`),
their references, templates and tests were **not** in the drop and do not
exist in the repo, in any local worktree, or in `~/workspace/custom-skills/`.

So the retro-loop orchestrator (`retro_loop.py`, this home) implements the
cycle layer itself, stdlib-only, against the SKILL.md specifications and the
PDF's handoff contract. It does not invent the missing scripts' behaviour:
where the original loop consumed one model-proposed diff per attempt, this
layer consumes one explicitly supplied diff per attempt (`--patch`), which is
the same unit with the same guardrails. What remains unproven until the real
scripts arrive is only the model-proposal step. Everything else in this doc
is implemented and smoke-tested (see §9).

## 1. The short version

| | verification-repair-loop | agent-retrospective |
|---|---|---|
| Role | Hands: bounded execution | Memory and judgment: learning and governance |
| Question | "Can this failing check be made to pass now?" | "What should change so this does not happen again?" |
| Time scale | Seconds to minutes | Minutes to weeks |
| Trigger | A failing check, a CI failure, a requested repair | A completed run, a post-mortem, a schedule, a release |
| Scope | One repository / one service, one check, one small change | Any work product, skill, prompt, workflow, or codebase |
| Output | A patch or an escalation, plus an attempt log | A review record, lessons, executable rules, lineage |
| Persistence | `.repair-loop/` (per project) + retro-loop `runs/` | `.retro/` (per project) + retro-loop `registry/` + Scribe |
| Fails by | Patching the wrong thing, burning tokens, editing the check | Grading without evidence, promoting noise, rulebook bloat |

**Operating principle:** the repair loop fixes the instance; the retrospective
changes the system. The handoff between them is the improvement. The two
halves never call each other — they communicate through files and exit codes,
so each stays independently runnable and auditable.

Enterprise additions (marked ◆ throughout): **(1)** an ops-failure lane beside
the code lane, **(2)** a check-authoring gate before any repair, **(3)**
escalation as a mandatory, first-class output, **(4)** Scribe as the fleet
lesson registry, **(5)** the existing daily self-improvement review as
Phase 4 (no new scheduler), **(6)** a metrics ledger, and **(7)** the proven
practices mined from Cortana's own self-improvement loop, seeded as the
retro-loop's first lessons (§7).

## 2. Why they stay separate skills

A single combined skill conflates two jobs with different risk profiles,
context needs, and triggers. Splitting yields: right-sized context (a routine
repair does not need the rubric or the rulebook); independent triggers (repair
on every failing check; retrospective nightly, weekly, or after a human fix);
separate permissions (the repair loop may edit tracked source; the
retrospective writes review state and rules — never code, never checks); and
clear failure attribution (wrong fix → inspect the loop; wrong learning →
inspect the retrospective). One name, one responsibility.

## 3. The cycle, phase by phase

### Phase 0 — Trigger

Event-driven (a check fails during a task, in CI, or in a pre-commit hook),
scheduled (a nightly repair pass; the daily review in Phase 4), or
human-initiated (a post-mortem after an incident or a release).

### Phase 0.5 ◆ — Check-authoring gate (enterprise addition 2)

The PDF says: "Before any repair, the authoritative check must be named. If
there is no check, the first output is a check, not a repair attempt." In the
enterprise cycle this is a **gate step with its own pass/fail**, because in
practice writing the check is most of the work and the easiest place to fool
yourself. No repair attempt — code lane or ops lane — starts until the gate
passes or a human approves the check. The gate requires:

1. **Success criteria written before reading any result** (the retrospective's
   Phase 0 rule, moved upstream to before the repair, not just before the
   review).
2. **The authoritative check named**: a command that exits 0 on success. In
   the ops lane this is a live-endpoint probe, not a log grep.
3. **Assertions-not-weakened as a standing rule**, acknowledged explicitly for
   the run. A patch that weakens an assertion is a failed attempt, never a fix.
4. **A protected-checks list**: the files that implement the check are named
   up front; any patch touching them is rejected at apply time.
5. **A check-quality note in the trajectory**: what the check does **not**
   cover. A passing check with an unstated blind spot is how weak fixes ship.
6. **A check authored in this cycle needs a named human approver.** The loop
   may propose a check; it may not grade its own homework unreviewed.

Gate failure exits 3 (setup error) and writes no trajectory — there is
nothing to review yet.

### Phase 1 — Detect and repair: two lanes

**Code lane (verification-repair-loop, as specified).** Run the check; if it
passes, skip to Phase 2. On failure: collect the failing output and tracked
source context; produce **one** minimal unified diff; reject it if it touches
the check or a protected path; `git apply`; recheck; on failure reverse-apply
and try again — up to **three attempts**, or two unusable diffs, or a patch
that cannot apply twice. Exits: 0 pass, 2 escalation, 3 setup error. Every
run writes a trajectory log (`loop-<timestamp>.md`) with the baseline, every
diff, every check output, and the final result.

**◆ Ops lane (enterprise addition 1).** Most fleet failures are not patchable
code: a service down after a VM replacement, relay messages sitting held, a
malformed cache, a dead daemon. The ops lane treats them with the same
discipline:

- The "check" is a **live-endpoint verification** (health endpoint, delivered
  count, a read-back), run before any remediation — baseline first.
- Remediation steps come only from **canonical runbooks / self-heal
  patterns**: reinstall a unit from its canonical workspace copy, restart the
  service, restore durable files from their home-directory copies — the
  patterns `~/workspace/system/self-heal/heal.py` already proves daily.
- After **each** remediation step, the live check is re-run. A step that does
  not move the check is a failed attempt, exactly as in the code lane.
- Same **three-attempt ceiling**, same no-progress stop, same escalation
  exit (2), and the trajectory log is written in **the same shape** as the
  code lane's, so the retrospective consumes both lanes identically.
- Never improvise a remediation that is not in a runbook. An unlisted fix is
  a hypothesis for the escalation record, not an attempt.

### Phase 2 — Review (agent-retrospective)

1. The review's success criteria are the ones written at the gate (Phase
   0.5) — never rewritten after seeing results.
2. Attach the trajectory log as the evidence. No evidence, no score.
3. Score correctness, verification, efficiency, robustness, and
   communication, each 1–5 with an evidence pointer.
4. Write the root cause. "The test failed" is a symptom; "the denominator
   assumed at least two elements" is a cause.
5. Record the attempt as pass or fail; preserve the raw output, including
   the failures. Deleting failure deletes the evidence that prevents
   repetition.

### ◆ Phase 2.5 — Escalation is a first-class output (enterprise addition 3)

When repair escalates (exit 2), the retrospective record is **mandatory, not
optional**, and it is a deliverable in its own right, not a shrug. It must
contain: the **hypothesis** (what the loop believed was wrong), **what was
tried** (the attempts, with pointers into the trajectory), **what a human
should try next**, and the **robustness and communication scores left open**.
A review with any rubric dimension ≤ 2 stays open. And per the mined rule in
§7: **machine-resolved is never human-accepted** — an escalation (or an
auto-fix) recorded by automation stays open until the human signals
acceptance. §9's walkthrough shows this path producing value; the PDF's
one-attempt clean fix is the easy case, not the proof.

### Phase 3 — Learn and institutionalize

For each lesson: **discard** one-off noise; **observe** a first occurrence
(the default); **promote** only after a second occurrence, or immediately
for a high-severity incident, and only if the pattern is identifiable from a
diff or check output. Promotion creates a rule with an executable check,
encoded in the cheapest executable form first (test, linter, scripted
preflight, rubric rule, prose instruction last). New rules start in
**observe** mode. Enforcement is a human gate (§6).

### ◆ Phase 4 — Enforce and prune, inside the daily review (enterprise addition 5)

There is **no new scheduler**. The existing `self-improvement-review` cron
(daily ~06:17 EST) is Phase 4: its inputs now include the retro-loop
trajectory logs (`runs/`), the registry's lessons and rules, and the metrics
ledger. In that pass the review: runs enforced rules (`retro check`
equivalent), computes the §8 metrics from the ledger, proposes promotions
(two-strike lessons), proposes enforcements, and proposes prunes (rules not
fired in 30 days, lessons that never recurred). **The review proposes;
Jamie enforces.** Turning a report into a gate is a human decision (§6),
because a false-positive gate blocks real work.

### ◆ Scribe — the fleet lesson registry (enterprise addition 4)

Per-repo `.retro/` (here: the retro-loop `registry/`) stays the local source
of record, but every promoted lesson and enforced rule is **also** written to
Scribe (127.0.0.1:9112, `user_id=cortana`), so lessons survive across repos
and across VM replacements — local state on this fleet has been wiped 13+
times in a single day. Each Scribe write is verified by id+hash search
read-back. Two known Scribe facts are standing rules of this cycle: the
embeddings cache is malformed, so "write verification FAILED [embeddings]"
is known noise and facts still land via WAL/sqlite (verify by search, not by
that line); and search hits need a **date check** before being treated as
current — same-clock-time facts from prior days surface as fresh.

## 4. The handoff contract

| Repair hands over | Content | Retrospective uses it as |
|---|---|---|
| `loop-<timestamp>.md` | Goal, check, gate note, baseline, per-attempt diff/command + output, final result | Trajectory evidence |
| patch files | The exact patch proposed at attempt N | Diff-level evidence for a lesson |
| Exit 0 | Check passes | Attempt result: pass |
| Exit 2 | Ceiling / no-progress stop | Attempt result: fail **plus a mandatory escalation record** |
| Exit 3 | Setup or gate error | A process finding, not a code finding |

| Retrospective hands back | Used by the next run as |
|---|---|
| `reviews/R-*.md` | Context for humans and future reviews |
| `lessons.json` (observed / promoted) | Candidates for rules |
| `rules.json` (observe / enforce / retired) | Preflight checks and CI gates |
| `lineage.jsonl` | Append-only audit trail of every mutation |
| Scribe registry entries | The same lessons, fleet-wide and replacement-proof |
| Metrics ledger rows | Phase 4 health computation |

Integration points: `preflight` (enforced rules must pass before repair) →
`repair` (either lane; writes the trajectory) → `review` (reads the
trajectory as evidence) → `learning` (lesson add/promote; Scribe write) →
`enforcement` (human gate; rules run in CI/preflight) → `maintenance`
(prune proposals in the daily review).

## 5. The autonomy envelope

**Allowed without approval** (inside Jamie's trusted-place authorization):
propose and apply one small patch to tracked text files in a git repository;
reverse-apply a failed patch; run a runbook remediation step in the ops lane;
write trajectory logs, review records, observed lessons, and Scribe registry
entries; run enforced rules and report; prune in dry-run mode.

**Requires explicit human approval:** enforcing a new rule (turns a report
into a gate); changing or deleting a check; raising the attempt ceiling (the
CLI refuses values above 3); editing protected check files; promoting a
high-severity rule immediately; deleting rules with prune (retirement is
reversible in the log but still a policy decision); merging a passing patch
that changes behaviour beyond the check (the check is necessary, not
sufficient); accepting an escalation as resolved (§2.5 rule).

**Stop-and-escalate matrix:** check passes after a patch → exit 0, hand the
log to the retrospective. Three failed attempts → exit 2, escalation record,
do not retry. Two unusable diffs → exit 2, the diagnosis is wrong. Patch
touches the check → reject, exit 2. Patch does not apply twice → stop,
refresh context or fix by hand. Check passes but a rubric dimension ≤ 2 →
keep the review open. Fix would require changing the check → stop; open a
separate review of the check. Rule produces false positives → back to
observe mode; do not enforce.

## 6. Scheduling patterns

Event-driven repair (recommended): run the loop whenever a check fails in CI
or during a task; every trajectory feeds a review. Nightly repair pass over
known failing checks. **Phase 4 rides the existing daily self-improvement
review (~06:17 EST)** — no weekly retro-loop cron is added; the daily
review's retro-loop step does the promote/prune/enforce-proposal pass and
folds the §8 metrics into its ledger. Release gate: enforced-rule check as a
CI step, with the rule set kept small enough to run in seconds.

## 7. ◆ Mined from Cortana's own self-improvement loop (enterprise addition 7)

Cortana has run an automatic self-improvement review loop since 2026-11-26
(cron `self-improvement-review`, daily + counter/state triggers; ledger at
`~/workspace/self-improvement-review-loop/ledger.md`). Review #13
(2026-11-30) measured a **recurrence rate of 11.7% (12 re-taught of 103
recorded corrections)** — the headline health metric this cycle inherits.
What has **proven** to work there is folded in as the retro-loop's first
real lessons (seeded in `retro-loop-lessons-seed-2026-12-01.json`, written
to the Scribe registry, each with its evidence pointer):

**Proven practices (adopted as cycle rules):**
1. **Automatic, not approval-gated — with reversibility as the safeguard.**
   Candidates apply in the same run, are verified by read-back, recorded in
   the ledger, and reported after the fact (Jamie's policy, 2026-11-26).
   Held only when evidence is weak or a standing rule conflicts.
2. **Counter-based + state-based triggers**, not just a schedule: 5
   corrections, the same failure ×3, idle ≥45 min, overnight window.
3. **Archive-never-delete** as the hard guard: every removal is an archive
   move with lineage; nothing is hard-deleted.
4. **Same-day promotion**: a correction becomes a dated standing operating
   rule in `~/AGENTS.md` the day it is learned, so the next run starts
   smarter — the two-strike rule's fleet-proven fast path for corrections
   Jamie states directly.
5. **Recurrence measurement as the health metric**: if the same lesson must
   be re-taught, the loop — not the lesson — is what gets fixed.

**Promoted standing rules (seeded as lessons):** a handoff's completion
report is a claim, not proof — verify against disk state (AGENTS.md, jaz
144/144 vs 64/144 on disk); a teammate's benchmark figures are claims until
re-measured — repetition does not verify them (29.1 vs ~16.4 tok/s);
board IDs are re-verified against the live board every run; Scribe hits
need a date check; never task a removal or deletion from a screenshot-
reported decision (the Jen Taylor pack reversal); verify identity, not
just existence (symlink-resolved GLBs); diagnose from the actual error,
not the standing assumption.

**What has NOT worked — encoded as the fix:** repair threads have been left
**machine-resolved but not human-accepted** (two boundary-overreach threads
paused and open with no correction text; three recorded machine-resolved,
each explicitly "keep open until Jamie signals"). Automation closing its
own findings is the loop grading its own homework. The retro-loop rule:
**machine-resolved is never human-accepted** — status stays open until the
human signals, and Phase 4 reports open escalations by age until they are
accepted or explicitly retired by Jamie.

## 8. Metrics (enterprise addition 6)

Recorded per cycle in `retro-loop-metrics-ledger.jsonl` (one JSON row per
run; definitions from PDF §8):

| Metric | Definition | Healthy direction |
|---|---|---|
| First-pass repair rate | Repairs fixed on attempt 1 / all repairs | Up |
| Mean attempts to fix | Average attempts per successful repair | Down, toward 1 |
| Escalation rate | Exit-2 runs / all runs | Down, but not zero — zero may mean the check is too easy |
| Recurrence rate | Lessons with occurrences ≥2 / all lessons (loop headline: corrections re-taught / recorded) | Down over time (baseline 11.7%) |
| Rule hit rate | Enforced-rule failures / check runs | Low but non-zero; a rule that never fires is a prune candidate |
| Rule staleness | Retired rules / total rules created | Non-zero; pruning is working |
| Cost per repair | Tokens or credits / successful repair | Down (this layer makes no model call; cost recorded as unmeasured, never invented) |
| Detection latency | Time from defect introduction to failing check | Down |

Read monthly (Phase 4 computes per-cycle). High first-pass rate **and**
high recurrence means symptoms are being fixed without institutionalizing —
the retrospective half is failing, not the repair half.

## 9. Walkthroughs and smoke evidence

**Escalation walkthrough (the path that matters).** A check fails; the gate
passes (criteria pre-written, coverage gap stated: "the check covers the
mean of non-empty lists; it does not cover empty input"). Attempt 1: a
patch changes the denominator — check still fails (empty input divides by
zero). Reverted. Attempt 2: a patch guards empty input but changes the
return contract the check asserts — fails. Reverted. Attempt 3: a patch
touches the check file itself — **rejected at apply time** (protected
path). Ceiling reached → exit 2. The mandatory escalation record states:
hypothesis (the aggregate contract itself is ambiguous for empty input —
code fix vs contract decision); what was tried (three logged attempts);
what a human should try next (decide the empty-input contract, then the
fix is one line); robustness and communication scores left open. The lesson
"aggregate functions assume at least two elements" is recorded as
**observed** (first strike). A later median() failure with the same shape
is the second strike → promotable to a rule with an executable check,
starting in observe mode. The escalation produced the contract question,
the lesson, and the evidence — that is the value; the patch was never the
only output.

**Smoke test (2026-12-01, this build).** `retro_loop.py` run in dry-run and
live modes against a scratch git repo under this home's `smoke/` folder:
(1) a trivially passing check → baseline pass, exit 0, trajectory +
metrics row written; (2) a deliberately failing check with no patch →
exit 2, trajectory + **mandatory escalation review** + observed lesson
written; (3) the cycle outcome written to Scribe and verified by id+hash
read-back. Outputs are preserved under `runs/`, `registry/reviews/`, and
the metrics ledger. Unproven, stated plainly: the model-proposal step of
the original `repair_loop.py` (the scripts were never ingested, §0) and
any live ops-lane remediation (the smoke ops check is a health probe only;
no real service was remediated in a test).

## 10. Failure modes and their fixes

Repair without retrospective → the same bug returns under a new name
(always attach the trajectory to a review; promote after the second
strike). Retrospective without artifacts → "looks good to me" scoring
(require fresh check output + trajectory; no evidence, no score). Weak
check → confident patch that passes for the wrong reason (the Phase 0.5
gate; strengthen the check before trusting the repair). Rule explosion →
prune, merge duplicates, keep only recently-fired rules. Editing the
check → protected paths, reject and escalate. Unbounded retries →
three-attempt ceiling, no-progress stop. First-occurrence promotion →
two-strike rule, high severity the only exception. Never pruning →
Phase 4 prune proposals. Treating a passing check as correctness → the
coverage-gap note and the robustness score. **Automation accepting its
own work → the §7 rule: machine-resolved is never human-accepted.**
Ops-lane improvisation → runbook-only remediation; anything else is a
hypothesis in the escalation record.

## 11. Quick start

```bash
cd ~/workspace/system/retro-loop
# Code lane, dry-run (trajectory + review, nothing applied)
python3 retro_loop.py --title "Smoke: passing check" \
  --check "python3 -m pytest tests/ -q" --project /path/to/repo \
  --criteria "pytest passes; no assertions weakened" \
  --coverage-gap "does not cover performance" \
  --no-weaken-assertions --protected tests/ --dry-run --scribe
# Ops lane (health probe as the check; remediation from a runbook)
python3 retro_loop.py --lane ops --title "Scribe down" \
  --check "curl -sf http://127.0.0.1:9112/health" \
  --remediate "python3 ~/workspace/system/self-heal/heal.py" \
  --criteria "Scribe /health returns 200" \
  --coverage-gap "does not cover embeddings-cache health" \
  --no-weaken-assertions --scribe
```

One sentence: **verification-repair-loop makes the check pass;
agent-retrospective makes sure the next run needs fewer repairs; the
retro-loop is the enterprise cycle that runs both — gated checks, two
lanes, mandatory escalations, a fleet registry, and a daily Phase 4 —
and the handoff between them is what turns a repair into an improvement.**
