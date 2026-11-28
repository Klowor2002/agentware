"""Checks: deterministic risk rules over cross-checked evidence.

Each check returns {name, status, detail} with status in
PASS / WARN / FAIL / UNKNOWN. UNKNOWN is a first-class result: missing or
conflicting evidence never silently becomes a pass.

The grade is computed from the check table alone — the LLM narrative in
reason.py cannot change it.
"""
from __future__ import annotations

PASS, WARN, FAIL, UNKNOWN = "PASS", "WARN", "FAIL", "UNKNOWN"


def _flag(gp: dict, key: str):
    v = gp.get(key)
    return None if v is None else str(v) == "1"


def run_checks(evidence: dict, xcheck: dict) -> list[dict]:
    gp = evidence.get("goplus")
    dex = evidence.get("dex")
    facts = xcheck["facts"]
    conflicted = {c["fact"] for c in xcheck["conflicts"]}
    out: list[dict] = []

    def add(name, status, detail):
        out.append({"name": name, "status": status, "detail": detail})

    # --- honeypot / tradability -------------------------------------------
    if gp is None:
        add("honeypot", UNKNOWN, "no GoPlus data this run")
    elif _flag(gp, "is_honeypot"):
        add("honeypot", FAIL, "GoPlus flags this token as a honeypot (buyers cannot sell)")
    else:
        add("honeypot", PASS, "not flagged as a honeypot")

    # --- taxes --------------------------------------------------------------
    if gp is None:
        add("sell_tax", UNKNOWN, "no GoPlus data this run")
    else:
        try:
            tax = float(gp.get("sell_tax") or 0)
            if tax >= 0.5:
                add("sell_tax", FAIL, f"sell tax {tax:.0%}")
            elif tax > 0.10:
                add("sell_tax", WARN, f"sell tax {tax:.0%}")
            else:
                add("sell_tax", PASS, f"sell tax {tax:.0%}")
        except (TypeError, ValueError):
            add("sell_tax", UNKNOWN, "sell tax unparsable")

    # --- supply control -------------------------------------------------------
    if gp is None:
        add("mintable", UNKNOWN, "no GoPlus data this run")
    elif _flag(gp, "is_mintable"):
        renounced = facts["owner_renounced"]["value"]
        add("mintable", WARN if renounced else FAIL,
            "contract can mint new supply" + (" but ownership is renounced"
            if renounced else " and ownership is live"))
    else:
        add("mintable", PASS, "supply is not mintable")

    # --- owner powers -----------------------------------------------------------
    if "owner" in conflicted:
        add("owner_powers", UNKNOWN, "sources disagree on the owner address")
    elif _flag(gp or {}, "can_take_back_ownership"):
        add("owner_powers", WARN, "ownership can be taken back after renounce")
    elif facts.get("owner_no_function", {}).get("value"):
        add("owner_powers", PASS,
            "no owner powers exist — contract has no owner() function "
            "and GoPlus reports no owner")
    elif facts["owner_renounced"]["value"]:
        add("owner_powers", PASS, "ownership renounced / no owner")
    elif facts["owner"]["value"]:
        add("owner_powers", WARN, "live owner retains contract powers")
    else:
        add("owner_powers", UNKNOWN, "owner state unknown")

    # --- holder concentration ---------------------------------------------------
    holders = (gp or {}).get("holders") or []
    if not holders:
        add("holder_concentration", UNKNOWN, "no holder distribution data")
    else:
        top10 = sum(float(h.get("percent") or 0) for h in holders[:10])
        if top10 > 0.80:
            add("holder_concentration", FAIL, f"top 10 holders hold {top10:.0%}")
        elif top10 > 0.50:
            add("holder_concentration", WARN, f"top 10 holders hold {top10:.0%}")
        else:
            add("holder_concentration", PASS, f"top 10 holders hold {top10:.0%}")

    # --- liquidity ----------------------------------------------------------------
    if dex is None or dex.get("top_liquidity_usd") is None:
        add("liquidity", UNKNOWN, "no pair liquidity data")
    elif dex.get("pair_count", 0) == 0:
        add("liquidity", FAIL, "no DEX pairs found — effectively untradeable")
    else:
        liq = dex["top_liquidity_usd"]
        if liq < 10_000:
            add("liquidity", FAIL, f"top pair liquidity only ${liq:,.0f}")
        elif liq < 100_000:
            add("liquidity", WARN, f"top pair liquidity ${liq:,.0f}")
        else:
            add("liquidity", PASS, f"top pair liquidity ${liq:,.0f}")

    # --- source verification -------------------------------------------------------
    if gp is None:
        add("source_verified", UNKNOWN, "no GoPlus data this run")
    elif _flag(gp, "is_open_source"):
        add("source_verified", PASS, "contract source is verified / open")
    else:
        add("source_verified", WARN, "contract source is not verified")

    return out


def grade(checks: list[dict]) -> str:
    """Deterministic grade from the check table."""
    statuses = [c["status"] for c in checks]
    if FAIL in statuses:
        return "DO NOT TOUCH"
    if statuses.count(UNKNOWN) >= 3:
        return "UNKNOWN — insufficient evidence"
    if WARN in statuses or UNKNOWN in statuses:
        return "CAUTION"
    return "LOW RISK (evidence-backed)"
