"""Trigger: how a run starts.

Two entry paths, same validation:
- CLI:   python3 src/agent.py --address 0x... --chain ethereum
- Inbox: addresses appended to inbox.txt (one per line, optional chain prefix
         like "bsc:0x...") are picked up by --watch-inbox runs.

Validation happens BEFORE any tool call: a malformed address or unsupported
chain rejects the run (exit code 4) with zero network traffic.
"""
from __future__ import annotations

import re
from pathlib import Path

CHAINS = {
    "ethereum": {"chain_id": 1, "rpc": "https://ethereum-rpc.publicnode.com",
                 "explorer": "https://etherscan.io"},
    "bsc": {"chain_id": 56, "rpc": "https://bsc-rpc.publicnode.com",
            "explorer": "https://bscscan.com"},
}

_ADDRESS_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")


class InputRejected(Exception):
    pass


def validate_address(raw: str) -> str:
    addr = raw.strip()
    if not _ADDRESS_RE.match(addr):
        raise InputRejected(f"not an EVM address: {raw!r}")
    return addr


def parse_trigger(line: str) -> tuple[str, str]:
    """Parse one inbox line -> (chain, address). Default chain: ethereum."""
    text = line.strip()
    if not text or text.startswith("#"):
        raise InputRejected("empty/comment line")
    chain = "ethereum"
    if ":" in text and not text.startswith("0x"):
        chain, _, text = text.partition(":")
        chain = chain.strip().lower()
    if chain not in CHAINS:
        raise InputRejected(f"unsupported chain: {chain}")
    return chain, validate_address(text)


def read_inbox(path: Path) -> list[tuple[str, str]]:
    """Return valid (chain, address) triggers; bad lines are reported, not fatal."""
    out = []
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            out.append(parse_trigger(line))
        except InputRejected:
            continue  # TODO(build): surface rejected lines in the run trace
    return out


def already_ran(runs_dir: Path, chain: str, address: str) -> bool:
    """Dedupe: a completed run folder for this token means do not re-run blindly."""
    tag = f"{chain}-{address.lower()}"
    return any(p.name.endswith(tag) for p in runs_dir.glob("*")) if runs_dir.exists() else False
