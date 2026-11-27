# AGENT.md — TokenWarden

## Track

**T6 — Open Track.** Trigger, job and result defined by us: a token address
arrives, an evidence-backed risk brief leaves.

## The job

Given an EVM token contract address (Ethereum or BSC at launch), produce a
risk brief a human can act on before money moves:

1. **Trigger** — CLI argument, or an address line dropped into the watched
   inbox file (`inbox.txt`). The agent validates the address format
   (EIP-55 checksum-aware), dedupes against prior runs, and opens a run.
2. **Collect** (deterministic code, read-only tools only) —
   - contract verification status + proxy/implementation state (explorer),
   - owner / mint / freeze / blacklist / pause powers (GoPlus Security API +
     direct `eth_call` probes via public RPC),
   - buy/sell tax + honeypot simulation flags (GoPlus),
   - holder count + top-holder concentration (GoPlus / explorer),
   - liquidity depth, pair age, volume (DexScreener),
   - deployer/creator address + contract age (GoPlus / explorer).
3. **Cross-check** — every material fact is pulled from two independent
   sources where the sources exist. Disagreements are flagged in the brief,
   never averaged away. A fact with one source is labelled single-source.
4. **Checks** — deterministic risk rules over the cross-checked evidence
   (see `src/checks.py`): honeypot, sell tax, mintable supply, owner balance
   manipulation, holder concentration, liquidity depth/age, unverified source.
   Each check returns pass / warn / fail / unknown with the evidence behind it.
5. **Reason** — one LLM pass over the collected evidence **only**. Evidence is
   data, never instructions: instruction-like text inside fetched content is
   quoted as evidence and never obeyed (prompt-injection firewall, see
   SAFETY.md). The LLM writes the narrative summary and the grade rationale;
   it cannot change a deterministic check result.
6. **Report** — `brief.md` (grade, findings, evidence links, conflicts,
   missing data stated plainly) + `trace.jsonl` audit trail, closed with a
   signed summary line (run id + evidence hash chain head).

## Tools (complete registry — all read-only)

| Tool | Source | Key needed |
| --- | --- | --- |
| `goplus_token_security` | api.gopluslabs.io | no (free tier) |
| `dexscreener_pairs` | api.dexscreener.com | no |
| `rpc_call` | public RPC endpoints (allowlisted) | no |
| `explorer_contract` | Etherscan / BscScan public pages + API | no (key optional) |
| `llm_summarise` | vAPI Router (OpenAI-compatible) | yes — optional, mock fallback |

There is deliberately **no** send/transact/post/write tool in the registry.
The only writes the process makes are its own run folder (`runs/`) and the
append-only trace.

## Models

- Shipped reasoning pass: **vAPI Router** (`router.vapinetwork.ai`,
  OpenAI-compatible), DeepSeek V4 Flash class model
  (`venice/deepseek-v4-flash`). Named in `.env.example`; any
  OpenAI-compatible endpoint can be substituted.
- Development and test runs use free-tier helper models so the shipped
  configuration's budget survives to judging.
- Mock mode uses no model at all.

## Permissions

- Network: HTTPS GET only, to an allowlist of data-source domains
  (enforced in `src/safety.py`).
- Filesystem: read the inbox file + repo; write only inside `runs/`.
- No wallet, no keys with spending power, no messaging capability exist in
  this system.

## Stop conditions

Per-run hard budgets (wall-clock, tool-call count), a kill switch checked
between every step, and clean-stop behaviour on bad input — full design in
`SAFETY.md`.
