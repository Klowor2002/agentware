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


def read_inbox_detailed(path: Path) -> tuple[list[tuple[str, str]], list[str]]:
    """Return (valid triggers, rejected lines).

    Bad lines are never fatal, but they are no longer silent either: the
    caller gets them back verbatim so a watch run can surface exactly
    what was skipped and why it was not acted on.
    """
    out: list[tuple[str, str]] = []
    rejected: list[str] = []
    if not path.exists():
        return out, rejected
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.strip().startswith("#"):
            continue
        try:
            out.append(parse_trigger(line))
        except InputRejected:
            rejected.append(line.strip())
    return out, rejected


def read_inbox(path: Path) -> list[tuple[str, str]]:
    """Return valid (chain, address) triggers; bad lines are skipped."""
    return read_inbox_detailed(path)[0]


def already_ran(runs_dir: Path, chain: str, address: str) -> bool:
    """Dedupe: a completed run folder for this token means do not re-run blindly."""
    tag = f"{chain}-{address.lower()}"
    return any(p.name.endswith(tag) for p in runs_dir.glob("*")) if runs_dir.exists() else False
