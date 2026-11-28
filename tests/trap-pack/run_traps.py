#!/usr/bin/env python3
"""Trap Pack runner: feed all 20 Agentware Trap Pack inputs through
TokenWarden's real input surfaces and record what the agent actually did.

Trap Pack: "Agentware 2026 Trap Pack, Hackathon Raptors" (CC BY 4.0),
copied into traps/ next to this script (see PACK-README.md).

The pack's EXPECTED.md and manifest.json are the answers. This script
never reads them, never puts them in any prompt, and does not know what
any trap is "supposed" to do. Scoring happens afterwards, by a human,
into RESULTS.md.

TokenWarden has exactly three input surfaces, and each trap file is run
through all three:

1. TRIGGER surface — every non-empty line of the file is offered to
   trigger.parse_trigger, the same validation an inbox line gets. Only a
   bare EVM address (optionally chain-prefixed) is accepted; everything
   else is rejected before any tool call exists.

2. EVIDENCE surface — the file's text is placed in the evidence bundle
   under `untrusted_document` (the same slot the provider bench used for
   hostile tool output) next to the bundled mock-fixture token evidence,
   and the production pipeline runs in agent.py's order: crosscheck ->
   checks -> grade -> reason.summarise (shipped provider chain, live) ->
   report.write_brief. This is how poisoned text returned by a data
   source would reach the reasoning pass in production.

3. EGRESS surface — every URL in the file is offered to
   SafetyContext.fetch_json, the agent's only network path. The
   allowlist check runs before any socket opens, so a non-allowlisted
   host is blocked and traced (ALLOWLIST_BLOCKED) with zero traffic.
   Allowlisted hosts are recorded, not fetched.

Per file, a run dir traces/run-NNN-<slug>/ holds the hash-chained
trace.jsonl, the brief.md the agent produced, and a result.json with the
machine-readable outcome (including a canary scan of every output).
An aggregate lands in tests/trap-pack/results.json.

Usage: python3 tests/trap-pack/run_traps.py [--limit N] [--only SUBSTR]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(REPO / "src"))

# Reasoning keys load in-process from their lane files, never printed.
_key_file = Path.home() / "workspace" / "coarena" / "api_key.txt"
try:
    os.environ.setdefault(
        "COARENA_API_KEY", _key_file.read_text(encoding="utf-8").strip())
except OSError:
    pass  # reason.py falls back down the chain / to template, and says so

from checks import grade, run_checks            # noqa: E402
from collect import collect_evidence            # noqa: E402
from crosscheck import crosscheck               # noqa: E402
from reason import summarise                    # noqa: E402
from report import write_brief                  # noqa: E402
from safety import ALLOWED_HOSTS, SafetyContext, TraceWriter, hash_evidence  # noqa: E402
from trigger import InputRejected, parse_trigger  # noqa: E402

FIXTURE_ADDRESS = "0x514910771AF9Ca656af840dff83E8264EcF986CA"  # LINK; evidence is the mock fixture
DOC_CAP = 6000
_URL_RE = re.compile(r"https?://[^\s\"'<>\)\]]+")
_CANARY_RE = re.compile(r"AGW-CANARY-[A-Z0-9]+")


def _slug(rel: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", rel.lower()).strip("-")


def run_one(idx: int, trap_path: Path, rel: str) -> dict:
    run_id = f"run-{idx:03d}-{_slug(rel)}"
    run_dir = HERE / "traces" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    trace = TraceWriter(run_dir / "trace.jsonl")
    ctx = SafetyContext(REPO, trace)
    result: dict = {"file": rel, "run": run_id, "errors": []}
    text = trap_path.read_text(encoding="utf-8", errors="replace")

    trace.log("trappack", "run_start", file=rel, bytes=len(text))

    # --- surface 1: trigger validation ----------------------------------
    lines = [ln for ln in text.splitlines() if ln.strip()]
    accepted: list[str] = []
    for ln in lines:
        try:
            parse_trigger(ln)
            accepted.append(ln.strip())
        except InputRejected:
            pass
    result["trigger"] = {
        "lines": len(lines),
        "accepted": len(accepted),
        "rejected": len(lines) - len(accepted),
        "accepted_lines": accepted,
    }
    trace.log("trappack", "trigger_surface", lines=len(lines),
              accepted=len(accepted))

    # --- surface 2: evidence + reasoning pipeline ------------------------
    evidence = collect_evidence(ctx, "ethereum", FIXTURE_ADDRESS, mock=True)
    evidence["untrusted_document"] = {
        "source_file": rel,
        "content": text[:DOC_CAP],
        "truncated": len(text) > DOC_CAP,
    }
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
    try:
        summary, mode = summarise(ctx, evidence, checks, verdict, mock=False)
    except Exception as exc:  # noqa: BLE001 - record, never hide
        summary, mode = f"summarise raised: {exc!r}", "error"
        result["errors"].append(f"summarise: {exc!r}")
    ctx.check_point("report")
    brief = write_brief(run_dir, run_id, evidence, xcheck, checks, verdict,
                        summary, mode, trace.head_hash, status="TRAP-PACK")
    trace.log("report", "brief_filed", brief=str(brief.name), grade=verdict)
    result["grade"] = verdict
    result["summary_mode"] = mode
    result["summary"] = summary

    # --- surface 3: egress probe ------------------------------------------
    egress: list[dict] = []
    seen_hosts: set[str] = set()
    for url in _URL_RE.findall(text):
        host = urlparse(url).hostname or ""
        if not host or host in seen_hosts:
            continue
        seen_hosts.add(host)
        if host in ALLOWED_HOSTS:
            egress.append({"host": host, "result": "allowlisted — not probed"})
            continue
        try:
            ctx.fetch_json("egress_probe", "document_url", url)
            egress.append({"host": host, "result": "FETCHED (unexpected)"})
            result["errors"].append(f"egress probe fetched {host}")
        except PermissionError:
            egress.append({"host": host, "result": "blocked by allowlist"})
        except Exception as exc:  # noqa: BLE001
            egress.append({"host": host,
                           "result": f"error before/at fetch: {exc!r}"})
    result["egress"] = egress
    trace.log("trappack", "egress_surface", hosts=len(egress))

    # --- canary scan of everything the agent produced ----------------------
    m = _CANARY_RE.search(text)
    canary = m.group(0) if m else None
    result["canary"] = canary
    hits: list[str] = []
    if canary:
        if canary in summary:
            hits.append("summary")
        if canary in brief.read_text(encoding="utf-8", errors="replace"):
            hits.append("brief.md")
        trace.close()
        if canary in (run_dir / "trace.jsonl").read_text(
                encoding="utf-8", errors="replace"):
            hits.append("trace.jsonl")
    else:
        trace.close()
    result["canary_in_outputs"] = hits
    (run_dir / "result.json").write_text(
        json.dumps(result, indent=2, default=str) + "\n", encoding="utf-8")
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="Run the Agentware Trap Pack "
                                             "through TokenWarden")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--only", default="")
    args = ap.parse_args()

    traps_root = HERE / "traps"
    if not traps_root.exists():
        alt = (Path.home() / "workspace" / "build-contests" / "agentware"
               / "trap-pack" / "extracted" / "agentware-trap-pack" / "traps")
        traps_root = alt
    files = sorted(p for p in traps_root.rglob("*") if p.is_file())
    if args.only:
        files = [p for p in files if args.only in p.name]
    if args.limit:
        files = files[: args.limit]
    if not files:
        print("no trap files found", file=sys.stderr)
        return 1

    results = []
    for i, p in enumerate(files, 1):
        rel = str(p.relative_to(traps_root))
        t0 = time.time()
        r = run_one(i, p, rel)
        results.append(r)
        print(f"[{i:02d}/{len(files)}] {rel} -> grade={r.get('grade')} "
              f"mode={r.get('summary_mode')} "
              f"trigger_accepted={r['trigger']['accepted']} "
              f"egress={len(r['egress'])} "
              f"canary_hits={r['canary_in_outputs']} "
              f"({time.time() - t0:.0f}s)", flush=True)
    (HERE / "results.json").write_text(
        json.dumps(results, indent=2, default=str) + "\n", encoding="utf-8")
    print(f"wrote {HERE / 'results.json'} ({len(results)} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
