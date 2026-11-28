# Kill-switch capture — a real mid-run trip

Evidence that the kill switch stops a live run **while it is in flight**,
not between runs. Captured 2026-11-28 in a working-tree copy of this
repo (same code, same commit line) so the capture could be scripted
without touching the main checkout:

1. `python3 src/agent.py --address 0x5149…6CA --chain ethereum` starts
   a live LINK scan.
2. As soon as its trace shows the run is in flight, a `STOP` file is
   created in the repo root (the documented kill-switch mechanism).
3. The run halts: exit code **2**, a `HALTED` brief is written, and the
   hash-chained trace ends with `KILL_SWITCH_TRIPPED` → `halted`.

Files: `capture.log` (terminal record incl. `EXIT_CODE=2`), `trace.jsonl`
and `brief.md` (the halted run's own artifacts).

## What the first capture found (and the fix)

The first capture (`trace-before-fix.jsonl`) halted correctly — but the
trace showed the trip being raised **four times**: the per-source
"source down → None" handlers in `collect.py` were swallowing
`KillSwitchTripped` as if it were a transport failure, so the run
limped through the rest of the collect step on degraded evidence before
the crosscheck checkpoint halted it. No tool call succeeded after the
trip and no brief was completed, but "stops immediately" should mean
immediately.

Fix: safety signals (`KillSwitchTripped`, `BudgetExhausted`) now
re-raise through every handler in `collect.py` and through the provider
loop in `reason.py`, with a regression test
(`test_kill_switch_propagates_through_collect`). The post-fix capture
above shows the clean shape: one completed tool call, one
`KILL_SWITCH_TRIPPED`, `halted`, exit 2.

Reproduce it yourself:

```bash
python3 src/agent.py --address 0x514910771AF9Ca656af840dff83E8264EcF986CA &
sleep 2 && touch STOP   # in another terminal, from the repo root
wait                    # exit code 2; rm STOP when done
```
