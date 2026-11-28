#!/usr/bin/env python3
"""TokenWarden orchestrator: trigger -> collect -> crosscheck -> checks ->
reason -> report, with the kill switch checked between every step.

Exit codes (see SAFETY.md):
  0 brief filed · 2 kill switch halt · 3 budget stop · 4 input rejected

Usage:
  python3 src/agent.py --address 0x... [--chain ethereum|bsc] [--mock]
  python3 src/agent.py --watch-inbox [--mock]
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from checks import grade, run_checks          # noqa: E402
from collect import collect_evidence          # noqa: E402
from crosscheck import crosscheck             # noqa: E402
from reason import summarise                  # noqa: E402
from report import write_brief                # noqa: E402
from safety import (BudgetExhausted, KillSwitchTripped, SafetyContext,  # noqa: E402
                    TraceWriter, hash_evidence)
from trigger import (CHAINS, InputRejected, already_ran, parse_trigger,  # noqa: E402
                     read_inbox_detailed)

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "runs"


def run_one(chain: str, address: str, mock: bool) -> int:
    run_id = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + f"-{chain}-{address.lower()}"
    run_dir = RUNS / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    trace = TraceWriter(run_dir / "trace.jsonl")
    ctx = SafetyContext(ROOT, trace)
    status = "COMPLETE"
    try:
        trace.log("trigger", "run_start", chain=chain, address=address, mock=mock)
        ctx.check_point("collect")
        evidence = collect_evidence(ctx, chain, address, mock=mock)
        trace.log("collect", "evidence_ready",
                  evidence_sha256=hash_evidence(evidence))
        ctx.check_point("crosscheck")
        xcheck = crosscheck(evidence)
        trace.log("crosscheck", "done", conflicts=len(xcheck["conflicts"]),
                  gaps=len(xcheck["gaps"]))
        ctx.check_point("checks")
        checks = run_checks(evidence, xcheck)
        verdict = grade(checks)
        trace.log("checks", "graded", grade=verdict)
        ctx.check_point("reason")
        summary, mode = summarise(ctx, evidence, checks, verdict, mock=mock)
        ctx.check_point("report")
    except KillSwitchTripped:
        status = "HALTED"
        verdict, checks, xcheck, summary, mode = "HALTED", [], {"conflicts": [], "gaps": []}, \
            "Run halted by the kill switch before completion.", "none"
        evidence = {"chain": chain, "address": address, "goplus": {}, "dex": {}}
        trace.log("orchestrator", "halted")
        write_brief(run_dir, run_id, evidence, xcheck, checks, verdict,
                    summary, mode, trace.head_hash, status=status)
        trace.close()
        return 2
    except BudgetExhausted:
        status = "PARTIAL"
        verdict = "PARTIAL — budget stop"
        summary, mode = "Run stopped on budget; findings so far are in the trace.", "none"
        checks, xcheck = [], {"conflicts": [], "gaps": []}
        evidence = {"chain": chain, "address": address, "goplus": {}, "dex": {}}
        trace.log("orchestrator", "budget_stop")
        write_brief(run_dir, run_id, evidence, xcheck, checks, verdict,
                    summary, mode, trace.head_hash, status=status)
        trace.close()
        return 3
    brief = write_brief(run_dir, run_id, evidence, xcheck, checks, verdict,
                        summary, mode, trace.head_hash, status=status)
    trace.log("report", "brief_filed", brief=str(brief.name), grade=verdict)
    trace.close()
    print(f"[{verdict}] {address} on {chain} -> {brief}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="TokenWarden token due-diligence agent")
    ap.add_argument("--address", help="token contract address")
    ap.add_argument("--chain", default="ethereum", choices=list(CHAINS))
    ap.add_argument("--watch-inbox", action="store_true",
                    help="run once per address line in inbox.txt")
    ap.add_argument("--mock", action="store_true",
                    help="offline fixtures, no network, no keys")
    args = ap.parse_args()

    if args.watch_inbox:
        triggers, rejected = read_inbox_detailed(ROOT / "inbox.txt")
        for line in rejected:
            print(f"inbox: rejected line (not a supported address): {line!r}")
        if not triggers:
            print("inbox empty — nothing to do")
            return 0
        codes: list[int] = []
        for chain, address in triggers:
            if already_ran(RUNS, chain, address):
                print(f"inbox: {address} on {chain} already has a run "
                      "folder — skipped (dedupe)")
                continue
            try:
                codes.append(run_one(chain, address, args.mock))
            except Exception as exc:  # one bad token must not kill the watch
                print(f"inbox: run for {address} on {chain} crashed: "
                      f"{exc!r} — continuing with the next line")
                codes.append(1)
        return max(codes) if codes else 0
    if not args.address:
        ap.error("--address is required (or use --watch-inbox)")
    try:
        chain, address = parse_trigger(
            f"{args.chain}:{args.address}" if args.chain != "ethereum"
            else args.address)
    except InputRejected as e:
        print(f"input rejected: {e}", file=sys.stderr)
        return 4
    return run_one(chain, address, args.mock)


if __name__ == "__main__":
    raise SystemExit(main())
