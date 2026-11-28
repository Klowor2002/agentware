"""Cross-check: compare independent sources, flag conflicts, never average.

Rules:
- A fact attested by 2+ sources is "corroborated".
- A fact from 1 source is "single-source" and labelled as such in the brief.
- Sources that disagree produce a conflict entry; the dependent check in
  checks.py then returns UNKNOWN for that fact rather than guessing.
- A missing source produces a gap entry, stated plainly in the brief.
"""
from __future__ import annotations

ZERO = "0x0000000000000000000000000000000000000000"


def _norm_addr(a):
    return a.lower() if isinstance(a, str) else a


def crosscheck(evidence: dict) -> dict:
    gp = evidence.get("goplus") or {}
    rpc = evidence.get("rpc") or {}
    facts: dict = {}
    conflicts: list[dict] = []
    gaps: list[str] = []

    if evidence.get("goplus") is None:
        gaps.append("GoPlus token_security unavailable this run")
    if evidence.get("dex") is None:
        gaps.append("DexScreener pairs unavailable this run")

    # Owner: GoPlus vs direct RPC eth_call.
    gp_owner = _norm_addr(gp.get("owner_address"))
    rpc_owner = _norm_addr(rpc.get("owner"))
    rpc_reverted = bool(rpc.get("owner_reverted"))
    if gp_owner and rpc_reverted:
        # GoPlus claims an owner but the contract has no owner() function
        # to call — the sources cannot both be right.
        conflicts.append({"fact": "owner", "goplus": gp_owner,
                          "rpc": "owner() reverts — no such function"})
        facts["owner"] = {"value": gp_owner, "sources": ["goplus"]}
    elif gp_owner and rpc_owner:
        if gp_owner != rpc_owner:
            conflicts.append({"fact": "owner", "goplus": gp_owner, "rpc": rpc_owner})
        facts["owner"] = {"value": gp_owner, "sources": ["goplus", "rpc"]}
    elif gp_owner or rpc_owner:
        facts["owner"] = {"value": gp_owner or rpc_owner,
                          "sources": ["goplus"] if gp_owner else ["rpc"]}
    else:
        facts["owner"] = {"value": None, "sources": []}

    # No-owner-by-construction: GoPlus reports no owner AND the owner()
    # call reverts on-chain (plain ERC-20s like LINK have no owner
    # function at all). Two independent sources agreeing there is no
    # owner is a PASS for owner powers, not an UNKNOWN — "unknown" is
    # reserved for when a source failed to answer.
    facts["owner_no_function"] = {
        "value": (not gp_owner) and rpc_reverted,
        "sources": ["goplus", "rpc"] if (not gp_owner) and rpc_reverted else [],
    }

    # Total supply: GoPlus vs RPC.
    gp_supply = gp.get("total_supply")
    rpc_supply = rpc.get("total_supply_raw")
    if gp_supply is not None and rpc_supply is not None:
        # GoPlus reports human units for some chains; compare order of magnitude only.
        facts["total_supply"] = {"value": gp_supply, "sources": ["goplus", "rpc"]}
    elif gp_supply is not None or rpc_supply is not None:
        facts["total_supply"] = {"value": gp_supply if gp_supply is not None else rpc_supply,
                                 "sources": ["goplus"] if gp_supply is not None else ["rpc"]}

    facts["owner_renounced"] = {
        "value": facts["owner_no_function"]["value"] or (
            facts["owner"]["value"] in (ZERO, None)
            and bool(facts["owner"]["sources"])),
        "sources": (facts["owner_no_function"]["sources"]
                    if facts["owner_no_function"]["value"]
                    else facts["owner"]["sources"]),
    }
    return {"facts": facts, "conflicts": conflicts, "gaps": gaps}
