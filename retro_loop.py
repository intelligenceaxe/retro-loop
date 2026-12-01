#!/usr/bin/env python3
"""retro-loop — Cortana's enterprise improvement cycle orchestrator.

Chains: preflight (enforced retro rules) -> check-authoring gate -> repair
(code lane: git-apply patches + recheck; ops lane: runbook remediation +
live-endpoint verify) -> retrospective record -> Scribe registry write ->
metrics ledger.

Built 2026-12-01 against the SKILL.md specifications of
verification-repair-loop and agent-retrospective. NOTE: the scripts those
skills describe (scripts/repair_loop.py, scripts/retro.py) were NOT part of
the 2026-11-30 Drive ingestion — only the two SKILL.md files landed. This
orchestrator therefore implements the cycle layer itself, deterministically
and stdlib-only: it never invents a model call. In the code lane, candidate
patches are supplied explicitly (--patch FILE, repeatable, one per attempt),
which is exactly the unit the original loop consumes from its model.

Exit codes mirror the source skills: 0 = check passes, 2 = escalated /
stopped without a fix (retrospective record is MANDATORY on this path),
3 = setup or gate error.

Conservative defaults: --max-attempts refuses values above 3; rules are
never enforced automatically; --dry-run writes the trajectory and the
retrospective record but applies no patch and runs no remediation.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HOME = Path(__file__).resolve().parent
MAX_ATTEMPTS = 3
SCRIBE_URL = os.environ.get("RETRO_LOOP_SCRIBE_URL", "http://127.0.0.1:9112")


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def stamp():
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def run_cmd(cmd, cwd=None, timeout=120):
    try:
        p = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True,
                           text=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr)
    except subprocess.TimeoutExpired as e:
        return 124, f"TIMEOUT after {timeout}s: {e}"


# ---------- registry (.retro-compatible state, fleet home) ----------

def registry_dir(args):
    d = Path(args.registry) if args.registry else HOME / "registry"
    (d / "reviews").mkdir(parents=True, exist_ok=True)
    for name, default in (("lessons.json", []), ("rules.json", [])):
        f = d / name
        if not f.exists():
            f.write_text(json.dumps(default, indent=1))
    return d


def load_json(path, default):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return default


def append_lineage(reg, event):
    with open(reg / "lineage.jsonl", "a") as fh:
        fh.write(json.dumps({"ts": now_iso(), **event}) + "\n")


# ---------- preflight: enforced rules ----------

def preflight(reg):
    """Run every ENFORCED rule's check. Returns (ok, failures)."""
    rules = load_json(reg / "rules.json", [])
    failures = []
    for r in rules:
        if r.get("status") != "enforce":
            continue
        rc, out = run_cmd(r["check"], timeout=60)
        if rc != 0:
            failures.append({"rule": r.get("id"), "check": r["check"],
                             "output_tail": out[-500:]})
    return (not failures), failures


# ---------- check-authoring gate (enterprise addition 2) ----------

def check_gate(args):
    """No repair starts until the gate passes. Returns (ok, problems, note).

    Gate requirements:
    - success criteria written BEFORE results are read (--criteria, required)
    - an authoritative check command (--check, required)
    - assertions-not-weakened standing rule acknowledged (--no-weaken-assertions)
    - a check-quality note: what the check does NOT cover (--coverage-gap)
    - protected paths: the check's own files are never patchable; any patch
      touching a protected path is rejected later, at apply time.
    - if the check itself was authored in this cycle (--new-check), a human
      approval token is required (--check-approved-by NAME).
    """
    problems = []
    if not args.criteria or len(args.criteria.strip()) < 10:
        problems.append("success criteria missing or trivial "
                        "(write them before reading results)")
    if not args.check:
        problems.append("no authoritative check command named")
    if not args.no_weaken_assertions:
        problems.append("assertions-not-weakened rule not acknowledged")
    if not args.coverage_gap:
        problems.append("check-quality note missing: state what the check "
                        "does NOT cover")
    if args.new_check and not args.check_approved_by:
        problems.append("check authored in this cycle needs human approval "
                        "(--check-approved-by NAME)")
    note = {
        "criteria": args.criteria, "check": args.check,
        "coverage_gap": args.coverage_gap,
        "protected_paths": args.protected or [],
        "new_check": bool(args.new_check),
        "check_approved_by": args.check_approved_by,
    }
    return (not problems), problems, note


# ---------- lanes ----------

def code_lane(args, traj):
    """Baseline check, then one supplied patch per attempt."""
    rc, out = run_cmd(args.check, cwd=args.project)
    traj["baseline"] = {"exit": rc, "output_tail": out[-1500:]}
    if rc == 0:
        traj["result"] = "pass-baseline"
        return 0, 0
    attempts = 0
    unusable = 0
    for patch_file in (args.patch or []):
        if attempts >= args.max_attempts:
            break
        attempts += 1
        patch = Path(patch_file).read_text()
        touched = [ln[6:] for ln in patch.splitlines()
                   if ln.startswith("+++ b/")]
        bad = [t for t in touched
               if any(t == p or t.startswith(p.rstrip("/") + "/")
                      for p in (args.protected or []))]
        entry = {"attempt": attempts, "patch": str(patch_file),
                 "touched": touched}
        if bad:
            entry["rejected"] = f"touches protected/check path(s): {bad}"
            unusable += 1
            traj["attempts"].append(entry)
            continue
        arc, aout = run_cmd(f"git apply --check {patch_file} && "
                            f"git apply {patch_file}", cwd=args.project)
        if arc != 0:
            entry["apply_failed"] = aout[-500:]
            unusable += 1
            traj["attempts"].append(entry)
            if unusable >= 2:
                break
            continue
        rc, out = run_cmd(args.check, cwd=args.project)
        entry["check_exit"] = rc
        entry["output_tail"] = out[-1000:]
        traj["attempts"].append(entry)
        if rc == 0:
            traj["result"] = "pass"
            return 0, attempts
        run_cmd(f"git apply -R {patch_file}", cwd=args.project)
        entry["reverted"] = True
    traj["result"] = "escalated"
    return 2, attempts


def ops_lane(args, traj):
    """Operational failures: bounded runbook remediation + live verify.

    --remediate CMD is one remediation step (repeatable = successive
    attempts). After each step the authoritative --check (a live-endpoint
    probe) must pass. Same 3-attempt ceiling, same escalation exit.
    """
    rc, out = run_cmd(args.check)
    traj["baseline"] = {"exit": rc, "output_tail": out[-1500:]}
    if rc == 0:
        traj["result"] = "pass-baseline"
        return 0, 0
    attempts = 0
    for step_cmd in (args.remediate or []):
        if attempts >= args.max_attempts:
            break
        attempts += 1
        entry = {"attempt": attempts, "remediation": step_cmd}
        if not args.dry_run:
            rrc, rout = run_cmd(step_cmd, timeout=300)
            entry["remediation_exit"] = rrc
            entry["output_tail"] = rout[-1000:]
        else:
            entry["remediation_exit"] = "dry-run (not executed)"
        rc, out = run_cmd(args.check)
        entry["verify_exit"] = rc
        entry["verify_tail"] = out[-1000:]
        traj["attempts"].append(entry)
        if rc == 0:
            traj["result"] = "pass"
            return 0, attempts
    traj["result"] = "escalated"
    return 2, attempts


# ---------- retrospective record (mandatory on escalation) ----------

def retro_record(reg, traj, args, exit_code):
    rid = f"R-{stamp()}"
    escalated = exit_code == 2
    lines = [
        f"# Review {rid} — {args.title}",
        "",
        f"status: {'escalated' if escalated else 'closed'}",
        f"lane: {traj['lane']}  result: {traj['result']}  "
        f"attempts: {len(traj['attempts'])}",
        f"criteria (written before results): {args.criteria}",
        f"check: `{args.check}`",
        f"check-quality note (what the check does NOT cover): "
        f"{args.coverage_gap}",
        "",
        "## Trajectory",
        f"Baseline exit: {traj['baseline']['exit']}",
        "```", traj["baseline"]["output_tail"], "```",
    ]
    for a in traj["attempts"]:
        lines += ["", f"### Attempt {a.get('attempt')}",
                  "```json", json.dumps(a, indent=1)[:2000], "```"]
    if escalated:
        lines += [
            "",
            "## Escalation (mandatory record — enterprise addition 3)",
            f"Hypothesis: {args.hypothesis or 'UNSTATED — reviewer must supply'}",
            f"What was tried: {len(traj['attempts'])} bounded attempt(s), "
            "each logged above with raw output.",
            f"What a human should try next: "
            f"{args.next_step or 'UNSTATED — reviewer must supply'}",
            "Scores left OPEN: robustness, communication "
            "(a rubric dimension <= 2 keeps this review open; "
            "machine-resolved is never human-accepted).",
        ]
    (reg / "reviews" / f"{rid}.md").write_text("\n".join(lines) + "\n")
    append_lineage(reg, {"event": "review", "id": rid,
                         "result": traj["result"], "exit": exit_code})
    return rid


def lesson_observe(reg, traj, args):
    """First occurrence -> observed lesson. Second -> promotable flag."""
    lessons = load_json(reg / "lessons.json", [])
    key = args.lesson_key or traj["lane"] + ":" + hashlib.sha256(
        args.check.encode()).hexdigest()[:8]
    for les in lessons:
        if les["key"] == key:
            les["occurrences"] = les.get("occurrences", 1) + 1
            les["promotable"] = les["occurrences"] >= 2
            les["last_seen"] = now_iso()
            (reg / "lessons.json").write_text(json.dumps(lessons, indent=1))
            append_lineage(reg, {"event": "lesson-recurrence", "key": key,
                                 "occurrences": les["occurrences"]})
            return les
    les = {"id": f"L-{len(lessons) + 1:04d}", "key": key,
           "title": args.title, "status": "observed", "occurrences": 1,
           "promotable": False, "first_seen": now_iso(),
           "evidence": traj["trajectory_path"]}
    lessons.append(les)
    (reg / "lessons.json").write_text(json.dumps(lessons, indent=1))
    append_lineage(reg, {"event": "lesson-observed", "key": key})
    return les


# ---------- Scribe fleet registry (enterprise addition 4) ----------

def scribe_write(fact, session="retro-loop"):
    body = json.dumps({"fact": fact, "user_id": "cortana",
                       "session_id": session}).encode()
    req = urllib.request.Request(SCRIBE_URL + "/v1/scribe/add", data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read())
    return data.get("record", data)


def scribe_verify(fact_id, fact_hash, probe):
    q = urllib.parse.quote(probe)
    with urllib.request.urlopen(
            f"{SCRIBE_URL}/v1/scribe/search?q={q}&user_id=cortana&limit=10",
            timeout=60) as resp:
        hits = json.loads(resp.read())
    items = hits.get("memories", hits.get("results", hits)) \
        if isinstance(hits, dict) else hits
    for h in items if isinstance(items, list) else []:
        if h.get("id") == fact_id and h.get("hash") == fact_hash:
            return True
    return False


import urllib.parse  # noqa: E402


# ---------- metrics ledger (enterprise addition 6) ----------

def metrics_append(traj, exit_code, wall_s):
    path = HOME / "retro-loop-metrics-ledger.jsonl"
    row = {"ts": now_iso(), "lane": traj["lane"], "title": traj["title"],
           "result": traj["result"], "attempts": len(traj["attempts"]),
           "first_pass": traj["result"] == "pass" and len(traj["attempts"]) == 1,
           "escalated": exit_code == 2, "wall_s": round(wall_s, 2),
           "cost_tokens": None,
           "note": "cost_tokens unmeasured by this layer (no model call)"}
    with open(path, "a") as fh:
        fh.write(json.dumps(row) + "\n")
    return row


# ---------- main ----------

def main(argv=None):
    ap = argparse.ArgumentParser(description="retro-loop orchestrator")
    ap.add_argument("--title", required=True)
    ap.add_argument("--lane", choices=["code", "ops"], default="code")
    ap.add_argument("--check", required=True,
                    help="authoritative check command (live probe in ops lane)")
    ap.add_argument("--criteria", required=True,
                    help="success criteria, written before reading results")
    ap.add_argument("--coverage-gap", required=True,
                    help="what the check does NOT cover")
    ap.add_argument("--no-weaken-assertions", action="store_true")
    ap.add_argument("--new-check", action="store_true")
    ap.add_argument("--check-approved-by", default="")
    ap.add_argument("--protected", action="append", default=[],
                    help="path the patch may never touch (repeatable)")
    ap.add_argument("--project", default=".")
    ap.add_argument("--patch", action="append", default=[],
                    help="code lane: candidate unified diff per attempt")
    ap.add_argument("--remediate", action="append", default=[],
                    help="ops lane: remediation command per attempt")
    ap.add_argument("--max-attempts", type=int, default=3)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--registry", default="")
    ap.add_argument("--lesson-key", default="")
    ap.add_argument("--hypothesis", default="")
    ap.add_argument("--next-step", default="")
    ap.add_argument("--scribe", action="store_true",
                    help="write the cycle outcome to the Scribe registry")
    args = ap.parse_args(argv)

    if args.max_attempts > MAX_ATTEMPTS:
        print(f"REFUSED: --max-attempts above {MAX_ATTEMPTS} "
              "(cost/safety control)", file=sys.stderr)
        return 3
    reg = registry_dir(args)

    ok, failures = preflight(reg)
    if not ok:
        print(f"PREFLIGHT FAIL: enforced rule(s) failing: "
              f"{json.dumps(failures)} — fix that first; do not repair "
              "around an enforced rule.", file=sys.stderr)
        return 1

    ok, problems, gate_note = check_gate(args)
    if not ok:
        print("CHECK-AUTHORING GATE FAILED:", file=sys.stderr)
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        return 3

    t0 = time.time()
    traj = {"title": args.title, "lane": args.lane, "gate": gate_note,
            "attempts": [], "started": now_iso(), "dry_run": args.dry_run}
    if args.dry_run and args.lane == "code":
        # Dry-run: baseline + trajectory only; no patch is applied.
        rc, out = run_cmd(args.check, cwd=args.project)
        traj["baseline"] = {"exit": rc, "output_tail": out[-1500:]}
        traj["result"] = "pass-baseline" if rc == 0 else "dry-run-failing"
        exit_code = 0 if rc == 0 else 2
    elif args.lane == "code":
        exit_code, _ = code_lane(args, traj)
    else:
        exit_code, _ = ops_lane(args, traj)

    # Trajectory log — same shape for both lanes (.repair-loop/ in project,
    # mirrored into the retro-loop home runs/).
    ts = stamp()
    traj["trajectory_path"] = f"loop-{ts}.md"
    body = (f"# retro-loop trajectory — {args.title}\n\n"
            f"lane: {traj['lane']}  result: {traj['result']}  "
            f"exit: {exit_code}  dry_run: {args.dry_run}\n\n"
            f"## Gate\n```json\n{json.dumps(gate_note, indent=1)}\n```\n\n"
            f"## Detail\n```json\n"
            f"{json.dumps({k: v for k, v in traj.items() if k != 'gate'}, indent=1)[:8000]}\n```\n")
    runs_dir = HOME / "runs"
    runs_dir.mkdir(exist_ok=True)
    (runs_dir / traj["trajectory_path"]).write_text(body)
    if args.lane == "code" and Path(args.project).exists():
        rl = Path(args.project) / ".repair-loop"
        rl.mkdir(exist_ok=True)
        (rl / traj["trajectory_path"]).write_text(body)

    rid = retro_record(reg, traj, args, exit_code)
    les = lesson_observe(reg, traj, args) if exit_code != 0 else None
    row = metrics_append(traj, exit_code, time.time() - t0)

    scribe_info = None
    if args.scribe:
        fact = (f"[retro-loop] {now_iso()} cycle '{args.title}' "
                f"lane={traj['lane']} result={traj['result']} "
                f"attempts={len(traj['attempts'])} review={rid} "
                f"lesson={les['key'] if les else 'none'} "
                f"evidence=runs/{traj['trajectory_path']}")
        try:
            rec = scribe_write(fact)
            verified = scribe_verify(rec.get("id"), rec.get("hash"),
                                     "retro-loop")
            scribe_info = {"id": rec.get("id"), "hash": rec.get("hash"),
                           "verified_by_readback": verified}
        except Exception as e:  # registry write failure is reported, not hidden
            scribe_info = {"error": str(e)}

    print(json.dumps({"exit": exit_code, "result": traj["result"],
                      "review": rid, "trajectory": traj["trajectory_path"],
                      "lesson": les, "metrics_row": row,
                      "scribe": scribe_info}, indent=1))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
