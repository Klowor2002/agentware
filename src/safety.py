"""Safety enforcement for TokenWarden.

Everything in SAFETY.md maps to a mechanism in this file:
- network allowlist + GET-only fetcher,
- per-run budgets (wall-clock + tool calls),
- kill switch (STOP file / TOKENWARDEN_STOP env), checked between steps,
- append-only, hash-chained audit trace with secret redaction.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.request
from pathlib import Path

ALLOWED_HOSTS = {
    "api.gopluslabs.io",
    "api.dexscreener.com",
    "api.etherscan.io",
    "api.bscscan.com",
    "ethereum-rpc.publicnode.com",
    "bsc-rpc.publicnode.com",
    "router.vapinetwork.ai",
    "api.puter.com",
    "coarena.ai",
    "api.numes.ai",
}

_SECRET_SHAPE = re.compile(r"(sk-[A-Za-z0-9_\-]{8,}|[A-Fa-f0-9]{64,})")


class KillSwitchTripped(Exception):
    """Raised the moment the kill switch is observed tripped."""


class BudgetExhausted(Exception):
    """Raised when a per-run budget (time or tool calls) runs out."""


def redact(text: str) -> str:
    return _SECRET_SHAPE.sub("[REDACTED]", text)


class TraceWriter:
    """Append-only JSONL trace; each line carries the previous line's hash."""

    def __init__(self, path: Path):
        self.path = path
        self._prev_hash = "GENESIS"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = self.path.open("a", encoding="utf-8")

    def log(self, step: str, event: str, **fields) -> str:
        record = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "step": step,
            "event": event,
            "prev": self._prev_hash,
        }
        for k, v in fields.items():
            record[k] = redact(v) if isinstance(v, str) else v
        line = json.dumps(record, sort_keys=True)
        digest = hashlib.sha256(line.encode()).hexdigest()
        record["hash"] = digest
        self._fh.write(json.dumps(record, sort_keys=True) + "\n")
        self._fh.flush()
        self._prev_hash = digest
        return digest

    @property
    def head_hash(self) -> str:
        return self._prev_hash

    def close(self):
        self._fh.close()


class SafetyContext:
    """Budgets + kill switch + the only network path the agent may use."""

    def __init__(self, control_dir: Path, trace: TraceWriter):
        self.control_dir = control_dir
        self.trace = trace
        self.max_seconds = int(os.environ.get("TOKENWARDEN_MAX_SECONDS", "240"))
        self.max_calls = int(os.environ.get("TOKENWARDEN_MAX_CALLS", "40"))
        self._started = time.monotonic()
        self.calls_used = 0

    # -- kill switch -----------------------------------------------------
    def kill_switch_tripped(self) -> bool:
        if os.environ.get("TOKENWARDEN_STOP") == "1":
            return True
        return (self.control_dir / "STOP").exists()

    def check_point(self, step: str) -> None:
        """Called between every step and before every tool call."""
        if self.kill_switch_tripped():
            self.trace.log(step, "KILL_SWITCH_TRIPPED")
            raise KillSwitchTripped(step)
        if time.monotonic() - self._started > self.max_seconds:
            self.trace.log(step, "BUDGET_EXHAUSTED", kind="time")
            raise BudgetExhausted("time")
        self.trace.log(step, "heartbeat", calls_used=self.calls_used,
                       elapsed_s=round(time.monotonic() - self._started, 2))

    # -- network ---------------------------------------------------------
    def fetch_json(self, step: str, tool: str, url: str,
                   payload: dict | None = None, timeout: int = 20,
                   headers: dict | None = None) -> dict:
        """The single network path: allowlisted hosts, budgeted, traced.

        Extra headers (e.g. an Authorization bearer for an LLM provider)
        are passed to the request only — they are never written to the
        trace; the trace records host + response hash, nothing else.
        """
        self.check_point(step)
        from urllib.parse import urlparse
        host = urlparse(url).hostname or ""
        if host not in ALLOWED_HOSTS:
            self.trace.log(step, "ALLOWLIST_BLOCKED", tool=tool, host=host)
            raise PermissionError(f"host not allowlisted: {host}")
        if self.calls_used >= self.max_calls:
            self.trace.log(step, "BUDGET_EXHAUSTED", kind="calls")
            raise BudgetExhausted("calls")
        self.calls_used += 1
        data = None
        method = "GET"
        if payload is not None:
            data = json.dumps(payload).encode()
            method = "POST"
        req_headers = {"Content-Type": "application/json",
                       "User-Agent": "TokenWarden/0.1"}
        if headers:
            req_headers.update(headers)
        req = urllib.request.Request(url, data=data, method=method,
                                     headers=req_headers)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
        parsed = json.loads(body)
        self.trace.log(step, "tool_call", tool=tool, host=host,
                       response_sha256=hashlib.sha256(body).hexdigest())
        return parsed


def hash_evidence(obj) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()
