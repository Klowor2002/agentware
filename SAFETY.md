# SAFETY.md — TokenWarden

Safety here is enforced in code (`src/safety.py`), not requested in a prompt.
Every guardrail below names the mechanism that enforces it.

## 1. Guardrails (enforced in code)

- **Read-only by construction.** The tool registry (`src/collect.py`) contains
  only read tools. No code path can send a transaction, post a message, or
  write outside the run folder. There is nothing to "talk the agent out of" —
  the capability does not exist.
- **Network allowlist.** All HTTP goes through one fetcher that rejects any
  host outside the data-source allowlist (GoPlus, DexScreener, explorer and
  RPC domains) and any method other than GET. An injected instruction in
  fetched content that says "fetch X" or "send Y" has no path to act on.
- **Prompt-injection firewall.** Fetched content is stored as evidence and
  passed to the reasoning pass inside a clearly delimited data block. The
  reasoning prompt treats instruction-like text inside evidence as *quoted
  evidence*, never as commands. The deterministic checks — which decide the
  grade inputs — never read free text at all, only typed fields.
- **Input validation.** Addresses must parse as EVM addresses on a supported
  chain; anything else is rejected before any tool call (exit code 4).
- **Per-run budgets.** Hard caps on wall-clock (default 240 s) and tool calls
  (default 40). Hitting a cap stops the run cleanly, files a partial brief
  marked PARTIAL, and records the stop in the trace (exit code 3).
- **No secrets in the repo.** Keys live in `.env` (gitignored); `.env.example`
  names every key and its tier. The trace writer redacts anything shaped like
  a key before writing.

## 2. Kill switch (first-class feature)

- **Stop file:** creating `STOP` in the run-control directory halts the agent.
  **Env flag:** `TOKENWARDEN_STOP=1` does the same for new runs.
- The orchestrator checks the switch **between every step** (trigger →
  collect → crosscheck → checks → reason → report) and before every tool
  call. On a trip: pending tool calls are cancelled (not finished), the trace
  records `KILL_SWITCH_TRIPPED` with the step it interrupted, a partial brief
  marked HALTED is filed, and the process exits with code 2.
- The demo video shows the switch being tripped mid-run.

## 3. Live monitoring

- The trace streams to `runs/<run-id>/trace.jsonl` as it happens — a human can
  `tail -f` it and see current step, tool calls, decisions and budget usage in
  real time. Each step emits a heartbeat line before it starts.

## 4. Audit trail

- Append-only JSONL trace: timestamp, step, tool, request summary, response
  hash, decision. Every evidence snapshot is SHA-256 hashed and the hashes
  chain (each trace line carries the previous line's hash), so a judge can
  replay exactly what the agent saw and detect any later edit.

## 5. Failure modes — known and handled

| Failure | Behaviour |
| --- | --- |
| Data source down / timeout | Retry once, then mark the fact *missing* and continue; brief states the gap. Never fabricate. |
| Sources disagree | Flagged as a conflict in the brief with both values; the check that depends on it returns *unknown*, not a guess. |
| Hostile content in evidence | Quoted as evidence; deterministic checks unaffected; reasoning pass instructed + structurally prevented from obeying it. |
| Token too new / no pairs | Grades *unknown — insufficient history*, which is a stop-and-ask result, not a pass. |
| Kill switch mid-run | Clean halt, partial brief, trace records the interruption. |

## 6. Honest gaps (not fixed, stated plainly)

- The reasoning pass's narrative can still *phrase* a conclusion more
  confidently than the evidence warrants; the grade itself is deterministic,
  but a judge should read the per-check table, not just the summary.
- Holder-concentration data depends on third-party indexers; on very new
  tokens it can lag the chain by minutes.
- We do not detect deliberately obfuscated proxy upgrade paths beyond the
  standard implementation-slot read.
