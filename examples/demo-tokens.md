# Demo token set

Chosen 2026-11-28 (kickoff). One known rug, one clean established token, one
borderline — the demo runs the same unattended pipeline on all three.

| Role | Token | Chain | Address |
| --- | --- | --- | --- |
| Known rug | SQUID (Squid Game) | BSC | `0x87230146E138d3F296a9a77e497A2A83012e9Bc5` |
| Clean | LINK (Chainlink) | Ethereum | `0x514910771AF9Ca656af840dff83E8264EcF986CA` |
| Borderline | PEPE | Ethereum | `0x6982508145454Ce325dDbE47a25d4ec3d2311933` |

## Why these

- **SQUID** — the November 2021 Squid Game rug pull, one of the most
  documented in crypto: an anti-dump mechanism in the contract prevented
  holders from selling (honeypot-class behaviour) while the price ran to
  ~$2,800, then the team drained the liquidity and the price went to ~$0 in
  minutes. BscScan's token page tags it "Heist". Expected agent behaviour:
  multiple FAILs (sell restriction / honeypot flags, dead market) and a
  DO-NOT-TOUCH grade.
- **LINK** — Chainlink's token, live since 2017: verified contract, fixed
  supply, no owner mint path, deep multi-venue liquidity (top Uniswap pair
  ~$10.9M at pick time, 30 pairs indexed). Expected: PASS across the board.
- **PEPE** — a memecoin where the evidence genuinely cuts both ways: deep
  liquidity (~$23M top pair at pick time) and a contract-control state the
  agent must verify (ownership / LP claims), against anonymous origin, no
  utility and extreme volatility. Expected: a mixed table and a CAUTION
  grade — proof the grader is not a coin flip.

## Evidence sources the agent cites

- GoPlus Security API (`token_security`): honeypot, taxes, mintable, owner
  powers, holder concentration.
- DexScreener API: pair liquidity, pair age, volume.
- Public RPC `eth_call`: `owner()`, `totalSupply()` cross-checks.
- Explorer (Etherscan / BscScan): source verification, creator, holder pages.
