"""Collect: read-only data pulls. Deterministic code — no LLM in this step.

Sources (all free, no key required at the shipped tier):
- GoPlus Security API  -> token_security: honeypot, taxes, mintable, owner
                          powers, holder concentration, contract age/creator.
- DexScreener API      -> pairs: liquidity, pair age, volume.
- Public RPC eth_call  -> owner() and totalSupply() as an independent
                          cross-check against the indexer data.

Every call goes through SafetyContext.fetch_json (allowlist + budget + trace).
A failed source yields None for its slice — missing data is stated, never
fabricated (see crosscheck.py).
"""
from __future__ import annotations

from safety import BudgetExhausted, KillSwitchTripped, SafetyContext
from trigger import CHAINS

# Safety signals are not source failures: a kill-switch trip or a budget
# stop raised inside a fetch must propagate immediately, never be
# swallowed by the per-source "source down -> None" handlers below.
_SAFETY_SIGNALS = (KillSwitchTripped, BudgetExhausted)

GOPLUS_URL = "https://api.gopluslabs.io/api/v1/token_security/{chain_id}?contract_addresses={addr}"
DEXSCREENER_URL = "https://api.dexscreener.com/latest/dex/tokens/{addr}"

# Function selectors (keccak-derived, standard ERC-20 / Ownable):
SEL_OWNER = "0x8da5cb5b"        # owner()
SEL_TOTAL_SUPPLY = "0x18160ddd"  # totalSupply()


def _rpc_call(ctx: SafetyContext, rpc_url: str, to: str, data: str) -> str | None:
    res = _rpc_call_raw(ctx, rpc_url, to, data)
    return res.get("result") if isinstance(res, dict) else None


def _rpc_call_raw(ctx: SafetyContext, rpc_url: str, to: str, data: str) -> dict | None:
    """Full eth_call response: a reverted call carries an `error` object
    instead of `result` — that distinction is evidence (see rpc_basics)."""
    try:
        res = ctx.fetch_json("collect", "rpc_call", rpc_url, payload={
            "jsonrpc": "2.0", "id": 1, "method": "eth_call",
            "params": [{"to": to, "data": data}, "latest"],
        })
    except _SAFETY_SIGNALS:
        raise
    except Exception:
        return None  # transport failure: unknown, not a revert
    return res if isinstance(res, dict) else None


def goplus_security(ctx: SafetyContext, chain: str, address: str) -> dict | None:
    chain_id = CHAINS[chain]["chain_id"]
    url = GOPLUS_URL.format(chain_id=chain_id, addr=address)
    try:
        res = ctx.fetch_json("collect", "goplus_token_security", url)
    except _SAFETY_SIGNALS:
        raise
    except Exception:
        return None  # source down -> missing, handled downstream
    result = (res.get("result") or {})
    return result.get(address.lower()) or result.get(address)


def dexscreener_pairs(ctx: SafetyContext, address: str) -> dict | None:
    try:
        res = ctx.fetch_json("collect", "dexscreener_pairs",
                             DEXSCREENER_URL.format(addr=address))
    except _SAFETY_SIGNALS:
        raise
    except Exception:
        return None
    pairs = res.get("pairs") or []
    if not pairs:
        return {"pair_count": 0, "top_liquidity_usd": None,
                "oldest_pair_created_at": None, "volume_24h_usd": None}
    pairs_sorted = sorted(pairs, key=lambda p: (p.get("liquidity") or {}).get("usd") or 0,
                          reverse=True)
    created = [p["pairCreatedAt"] for p in pairs if p.get("pairCreatedAt")]
    return {
        "pair_count": len(pairs),
        "top_liquidity_usd": (pairs_sorted[0].get("liquidity") or {}).get("usd"),
        "oldest_pair_created_at": min(created) if created else None,
        "volume_24h_usd": sum((p.get("volume") or {}).get("h24") or 0 for p in pairs),
        "top_pair_url": pairs_sorted[0].get("url"),
    }


def rpc_basics(ctx: SafetyContext, chain: str, address: str) -> dict:
    rpc = CHAINS[chain]["rpc"]
    out: dict = {"owner": None, "total_supply_raw": None,
                 "owner_reverted": False}
    try:
        res = _rpc_call_raw(ctx, rpc, address, SEL_OWNER)
        if isinstance(res, dict) and res.get("error"):
            # The contract has no owner() function at all (the call
            # reverts) — positive evidence of "no owner", distinct from a
            # transport failure. Plain ERC-20s like LINK behave this way.
            out["owner_reverted"] = True
        owner_raw = res.get("result") if isinstance(res, dict) else None
        if owner_raw and len(owner_raw) >= 42:
            out["owner"] = "0x" + owner_raw[-40:]
    except _SAFETY_SIGNALS:
        raise
    except Exception:
        pass  # transport failure: absence is unknown, not evidence
    try:
        supply_raw = _rpc_call(ctx, rpc, address, SEL_TOTAL_SUPPLY)
        if supply_raw:
            out["total_supply_raw"] = int(supply_raw, 16)
    except _SAFETY_SIGNALS:
        raise
    except Exception:
        pass
    return out


def collect_evidence(ctx: SafetyContext, chain: str, address: str,
                     mock: bool = False) -> dict:
    """Assemble the evidence bundle for one token. Mock mode returns fixtures."""
    if mock:
        return _mock_evidence(chain, address)
    return {
        "chain": chain,
        "address": address,
        "goplus": goplus_security(ctx, chain, address),
        "dex": dexscreener_pairs(ctx, address),
        "rpc": rpc_basics(ctx, chain, address),
    }


def _mock_evidence(chain: str, address: str) -> dict:
    """Bundled fixture shaped like the real sources, for offline judge runs."""
    return {
        "chain": chain,
        "address": address,
        "goplus": {
            "token_name": "Fixture Token", "token_symbol": "FIX",
            "is_honeypot": "0", "buy_tax": "0", "sell_tax": "0",
            "is_mintable": "0", "owner_address": "0x0000000000000000000000000000000000000000",
            "can_take_back_ownership": "0", "holder_count": "12500",
            "total_supply": "1000000000", "is_open_source": "1",
            "holders": [{"address": "0xholder1", "percent": "0.04"},
                        {"address": "0xholder2", "percent": "0.03"}],
        },
        "dex": {"pair_count": 4, "top_liquidity_usd": 2500000,
                "oldest_pair_created_at": 1600000000000, "volume_24h_usd": 150000,
                "top_pair_url": "https://dexscreener.com/fixture"},
        "rpc": {"owner": "0x0000000000000000000000000000000000000000",
                "total_supply_raw": 1000000000},
    }
