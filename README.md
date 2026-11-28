# TokenWarden — Autonomous Token Due-Diligence Agent

*Agentware 2026 · Open Track (T6) · Working title — may change before submission.*

## What it does

You hand it a token contract address. It investigates the token end-to-end —
contract powers, holder concentration, liquidity, deployer history — cross-checks
every material fact against two independent sources, and files a **signed risk
brief** a human can act on. No human in the loop unless a hard safety gate trips.

It is the agent you run *before* money moves. It has **no write tools at all**:
it cannot transact, send, post, or modify anything outside its own run folder.
That is not a policy promise — the tool registry contains only read tools.

## Quickstart (under 15 minutes)

```bash
git clone https://github.com/Klowor2002/agentware && cd agentware
cp .env.example .env        # optional — mock mode needs no keys at all
python3 src/agent.py --address 0x514910771AF9Ca656af840dff83E8264EcF986CA --chain ethereum
```

- **Mock mode (no keys, no network):** `python3 src/agent.py --mock --address <addr>`
  runs the full pipeline against bundled evidence fixtures and produces a real
  brief + trace, so a judge can see the whole flow offline.
- **Live mode:** works with zero API keys against free public endpoints
  (GoPlus Security API, DexScreener API, public RPC). An LLM key enables the
  reasoning pass that writes the narrative summary — shipped chain is
  Coarena (`COARENA_API_KEY`) with a Numes free-tier fallback, see
  `.env.example`; without any key, the brief is generated from the
  deterministic checks alone and says so.

## What a run produces

- `runs/<run-id>/brief.md` — the risk brief: grade, per-check findings, evidence links.
- `runs/<run-id>/trace.jsonl` — append-only audit trace: what the agent saw,
  decided, which tools it called, what came back, with a SHA-256 hash of every
  evidence snapshot.
- Exit code 0 = brief filed; 2 = halted by kill switch; 3 = stopped on budget;
  4 = input rejected (bad address / unsupported chain).

## Layout

```
src/        the agent (trigger → collect → crosscheck → checks → reason → report)
tests/      safety-gate unit tests + Trap Pack results (tests/trap-pack/)
traces/     example run traces
examples/   demo token set (one rug, one clean, one borderline)
```

See `AGENT.md` for architecture, tools and models, and `SAFETY.md` for the
guardrails, kill switch and audit design.

## Honest limits

- Public data only: it cannot see off-chain facts (team identity, private
  agreements). Missing data is reported as missing, never guessed.
- A clean brief is not investment advice and not a guarantee — it is evidence,
  organised. New contracts with no history grade as *unknown*, not *safe*.
- Trap Pack: results are committed in `tests/trap-pack/RESULTS.md`, including
  the cases that got through, with notes.

## Licence

MIT.
