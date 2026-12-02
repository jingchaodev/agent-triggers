# 20: Absence Triggers inside the runtime

**What to build:** The runtime evaluates Absence Triggers over the Event store on a schedule and emits one Event per overdue anchor, once.

**Blocked by:** 03 Runtime: run an email Trigger over a local folder, dedupe, emit Events, advance Cursor

**Status:** in-progress

- [ ] Pure evaluation exists (done in draft)
- [ ] Re-evaluation does not re-fire
- [ ] Follow-up arriving late cancels a not-yet-fired absence
