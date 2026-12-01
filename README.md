# retro-loop

**One autonomous improvement cycle from two skills — with enterprise additions.**

The retro-loop combines **verification-repair-loop** (the hands: bounded
execution — run a check, propose one minimal fix, recheck, stop after three
attempts) and **agent-retrospective** (the memory: evidence-based reviews,
two-strike lesson promotion, observe→enforce rules, pruning) into a single
cycle for Cortana, the AXE fleet's operator agent. The repair loop fixes the
instance; the retrospective changes the system; the handoff between them —
files and exit codes only — is the improvement.

Full design: [`retro-loop-enterprise-cycle-2026-12-01.md`](retro-loop-enterprise-cycle-2026-12-01.md)

## The cycle

```
preflight (enforced rules pass?)
  → check-authoring gate (criteria written first, check named,
    assertions-not-weakened, protected paths, coverage-gap note)
  → repair — code lane (git-apply patch + recheck)
           | ops lane (runbook remediation + live-endpoint verify)
  → retrospective record (mandatory on escalation)
  → lesson observe / promote (two-strike rule)
  → Scribe fleet registry write (verified by id+hash read-back)
  → metrics ledger row
Phase 4 (daily, inside the existing self-improvement review):
  promote / prune / enforce PROPOSALS — enforcement is a human gate
```

## Enterprise additions (vs the source design)

1. **Ops-failure lane** — services down after VM replacements, held relay
   messages, malformed caches, dead daemons: bounded runbook remediation,
   live-endpoint verification after each step, same 3-attempt ceiling, same
   trajectory shape, so one retrospective consumes both lanes.
2. **Check-authoring gate** — "if there is no check, the first output is a
   check" is a pass/fail gate *before* any repair, with pre-written success
   criteria, a protected-checks list, and a stated coverage gap.
3. **Escalation is a first-class output** — exit 2 produces a mandatory
   record: hypothesis, what was tried, what a human should try next, scores
   left open. Machine-resolved is never human-accepted.
4. **Scribe as the fleet lesson registry** — per-repo state stays local, but
   promoted lessons and enforced rules are also written to Scribe so they
   survive across repos and VM replacements.
5. **Phase 4 rides the existing daily self-improvement review** — no new
   scheduler; the review proposes, Jamie enforces.
6. **Metrics ledger** — first-pass rate, mean attempts, escalation rate,
   recurrence rate (baseline **11.7%**, inherited from Cortana's loop),
   rule hit/staleness, cost per repair.
7. **Mined, proven practices** — Cortana's own self-improvement loop
   (running since 2026-11-26) distilled into the retro-loop's first real
   lessons: automatic-not-approval-gated operation with reversibility as
   the safeguard, counter/state triggers, archive-never-delete, same-day
   promotion of corrections into standing rules, recurrence as the health
   metric — plus what did *not* work, encoded as the fix
   (`retro-loop-lessons-seed-2026-12-01.json`).

## Run the smoke path

```bash
python3 retro_loop.py --title "Smoke: passing check" \
  --check "python3 check.py" --project /path/to/repo \
  --criteria "check.py passes; no assertions weakened" \
  --coverage-gap "what the check does not cover" \
  --no-weaken-assertions --protected check.py --dry-run --scribe
```

Exit codes mirror the source skills: `0` pass, `2` escalated (record
mandatory), `3` setup/gate error. `--max-attempts` above 3 is refused.
Rules are never enforced automatically.

## Honest gap

The two skills were ingested as SKILL.md specifications only — the scripts
they describe (`repair_loop.py`, `retro.py`) were not in the source drop.
`retro_loop.py` here implements the cycle layer against those specs,
stdlib-only, and says so wherever it matters (see `skills/PROVENANCE.md`).

## Layout

| File | What |
|---|---|
| `retro-loop-enterprise-cycle-2026-12-01.md` | The full enterprise cycle doc |
| `retro_loop.py` | The orchestrator (gate → lanes → review → Scribe → metrics) |
| `retro-loop-metrics-ledger.jsonl` | Per-cycle metrics rows + baseline |
| `retro-loop-lessons-seed-2026-12-01.json` | First lessons, mined from Cortana's loop |
| `skills/` | Vendored SKILL.md copies of the two underlying skills + provenance |
| `cron/` | The Phase 4 step as installed in the daily review cron |

MIT licensed.
