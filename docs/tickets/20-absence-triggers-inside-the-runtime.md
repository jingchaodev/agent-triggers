# 20: Absence Triggers inside the runtime

**What to build:** The runtime evaluates Absence Triggers over the Event store on a schedule and emits one Event per overdue anchor, once.

**Blocked by:** 03 Runtime: run an email Trigger over a local folder, dedupe, emit Events, advance Cursor

**Status:** done-in-draft

- [x] Pure evaluation exists, anchor mode and heartbeat mode
- [x] Re-evaluation does not re-fire (deterministic ids, `INSERT OR IGNORE`)
- [x] Follow-up arriving late cancels a not-yet-fired absence
- [x] Heartbeat start is recorded at first run (cursor)
- [ ] Scheduler that calls `run_derived` on the Trigger's `schedule` (the CLI `derive` command runs it once)
