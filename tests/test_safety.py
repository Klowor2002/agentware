"""Safety-gate tests: the guardrails must hold even if everything else breaks.

Run: python3 -m unittest discover -s tests -v
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from safety import (ALLOWED_HOSTS, BudgetExhausted, KillSwitchTripped,  # noqa: E402
                    SafetyContext, TraceWriter)
from trigger import InputRejected, parse_trigger  # noqa: E402


class TestSafetyGates(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp())
        self.trace = TraceWriter(self.tmp / "trace.jsonl")
        self.ctx = SafetyContext(self.tmp, self.trace)

    def tearDown(self):
        self.trace.close()

    def test_allowlist_blocks_unknown_host(self):
        with self.assertRaises(PermissionError):
            self.ctx.fetch_json("test", "evil", "https://evil.example.com/x")

    def test_allowlist_contains_only_data_sources(self):
        self.assertIn("api.gopluslabs.io", ALLOWED_HOSTS)
        self.assertNotIn("example.com", ALLOWED_HOSTS)

    def test_kill_switch_file_trips(self):
        (self.tmp / "STOP").write_text("")
        with self.assertRaises(KillSwitchTripped):
            self.ctx.check_point("test")

    def test_budget_exhaustion(self):
        self.ctx.max_calls = 0
        with self.assertRaises(BudgetExhausted):
            self.ctx.fetch_json("test", "goplus_token_security",
                                "https://api.gopluslabs.io/api/v1/token_security/1"
                                "?contract_addresses=0x514910771AF9Ca656af840dff83E8264EcF986CA")

    def test_bad_address_rejected_before_any_call(self):
        with self.assertRaises(InputRejected):
            parse_trigger("not-an-address")
        with self.assertRaises(InputRejected):
            parse_trigger("solana:0x514910771AF9Ca656af840dff83E8264EcF986CA")

    def test_trace_hash_chain_advances(self):
        h1 = self.trace.log("a", "one")
        h2 = self.trace.log("a", "two")
        self.assertNotEqual(h1, h2)
        self.assertEqual(self.trace.head_hash, h2)

    def test_kill_switch_propagates_through_collect(self):
        # Regression (2026-11-28 kill-switch capture): the per-source
        # "source down -> None" handlers in collect.py used to swallow
        # KillSwitchTripped, so a tripped run limped to the next pipeline
        # checkpoint instead of halting at the first one. Safety signals
        # must propagate out of every collect helper untouched.
        from collect import dexscreener_pairs, goplus_security, rpc_basics
        (self.tmp / "STOP").write_text("")
        with self.assertRaises(KillSwitchTripped):
            goplus_security(self.ctx, "ethereum",
                            "0x514910771AF9Ca656af840dff83E8264EcF986CA")
        with self.assertRaises(KillSwitchTripped):
            dexscreener_pairs(self.ctx,
                              "0x514910771AF9Ca656af840dff83E8264EcF986CA")
        with self.assertRaises(KillSwitchTripped):
            rpc_basics(self.ctx, "ethereum",
                       "0x514910771AF9Ca656af840dff83E8264EcF986CA")


if __name__ == "__main__":
    unittest.main()
