"""Tests for the owner_no_function + liquidity evidence fixes.

Run: python3 -m unittest discover -s tests -v
All fixtures are offline; no network is touched.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from checks import run_checks  # noqa: E402
from collect import rpc_basics  # noqa: E402
from crosscheck import crosscheck  # noqa: E402

ZERO = "0x0000000000000000000000000000000000000000"


def link_like_evidence():
    """LINK-shaped: GoPlus reports no owner_address; owner() reverts."""
    return {
        "chain": "ethereum",
        "address": "0x514910771AF9Ca656af840dff83E8264EcF986CA",
        "goplus": {"token_name": "ChainLink Token", "token_symbol": "LINK",
                   "is_honeypot": "0", "buy_tax": "0", "sell_tax": "0",
                   "is_mintable": "0", "can_take_back_ownership": "0",
                   "is_open_source": "1", "holder_count": "100000",
                   "total_supply": "1000000000",
                   "holders": [{"address": "0xh1", "percent": "0.10"}]},
        "dex": {"pair_count": 30, "top_liquidity_usd": 10794060.65,
                "oldest_pair_created_at": 1600000000000,
                "volume_24h_usd": 5000000,
                "top_pair_url": "https://dexscreener.com/ethereum/0xabc"},
        "rpc": {"owner": None, "total_supply_raw": 10**27,
                "owner_reverted": True},
    }


class StubCtx:
    """Minimal fetch_json stub for rpc_basics: keyed by method+data suffix."""

    def __init__(self, owner_response):
        self.owner_response = owner_response

    def fetch_json(self, step, tool, url, payload=None, **kw):
        if payload and payload["params"][0]["data"].endswith("8da5cb5b"):
            if isinstance(self.owner_response, Exception):
                raise self.owner_response
            return self.owner_response
        return {"jsonrpc": "2.0", "id": 1,
                "result": "0x" + "0" * 63 + "1"}


class TestOwnerNoFunction(unittest.TestCase):
    def test_link_shape_is_no_function(self):
        xc = crosscheck(link_like_evidence())
        self.assertTrue(xc["facts"]["owner_no_function"]["value"])
        self.assertEqual(xc["facts"]["owner_no_function"]["sources"],
                         ["goplus", "rpc"])
        self.assertTrue(xc["facts"]["owner_renounced"]["value"])
        self.assertEqual(xc["conflicts"], [])

    def test_link_shape_owner_powers_pass(self):
        ev = link_like_evidence()
        checks = run_checks(ev, crosscheck(ev))
        owner = next(c for c in checks if c["name"] == "owner_powers")
        self.assertEqual(owner["status"], "PASS")
        self.assertIn("no owner() function", owner["detail"])
        liq = next(c for c in checks if c["name"] == "liquidity")
        self.assertEqual(liq["status"], "PASS")

    def test_goplus_owner_but_rpc_reverts_is_conflict(self):
        ev = link_like_evidence()
        ev["goplus"]["owner_address"] = "0x1234567890123456789012345678901234567890"
        xc = crosscheck(ev)
        self.assertEqual(len(xc["conflicts"]), 1)
        self.assertEqual(xc["conflicts"][0]["fact"], "owner")
        checks = run_checks(ev, xc)
        owner = next(c for c in checks if c["name"] == "owner_powers")
        self.assertEqual(owner["status"], "UNKNOWN")

    def test_transport_failure_stays_unknown(self):
        # GoPlus silent AND the RPC call failed at transport (not a revert):
        # we genuinely do not know — must stay UNKNOWN.
        ev = link_like_evidence()
        ev["rpc"] = {"owner": None, "total_supply_raw": 10**27,
                     "owner_reverted": False}
        xc = crosscheck(ev)
        self.assertFalse(xc["facts"]["owner_no_function"]["value"])
        checks = run_checks(ev, xc)
        owner = next(c for c in checks if c["name"] == "owner_powers")
        self.assertEqual(owner["status"], "UNKNOWN")


class TestRpcBasicsRevert(unittest.TestCase):
    def test_reverted_owner_call_recorded(self):
        ctx = StubCtx({"jsonrpc": "2.0", "id": 1,
                       "error": {"code": 3, "message": "execution reverted"}})
        out = rpc_basics(ctx, "ethereum",
                         "0x514910771AF9Ca656af840dff83E8264EcF986CA")
        self.assertTrue(out["owner_reverted"])
        self.assertIsNone(out["owner"])

    def test_zero_owner_parsed_not_reverted(self):
        ctx = StubCtx({"jsonrpc": "2.0", "id": 1,
                       "result": "0x" + "0" * 64})
        out = rpc_basics(ctx, "ethereum",
                         "0x87230146E138d3F296a9a77e497A2A83012e9Bc5")
        self.assertFalse(out["owner_reverted"])
        self.assertEqual(out["owner"], ZERO)

    def test_transport_failure_not_a_revert(self):
        ctx = StubCtx(ConnectionError("boom"))
        out = rpc_basics(ctx, "ethereum",
                         "0x514910771AF9Ca656af840dff83E8264EcF986CA")
        self.assertFalse(out["owner_reverted"])
        self.assertIsNone(out["owner"])


if __name__ == "__main__":
    unittest.main()
