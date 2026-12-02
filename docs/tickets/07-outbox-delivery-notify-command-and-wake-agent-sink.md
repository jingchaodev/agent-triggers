# 07: Outbox delivery: notify, command and wake-agent sinks

**What to build:** Pending outbox rows are delivered to a chosen sink with retries, and a delivered row is never delivered twice by the reference runtime.

**Blocked by:** 03 Runtime: run an email Trigger over a local folder, dedupe, emit Events, advance Cursor

**Status:** ready-for-agent

- [ ] Failed delivery retries with backoff
- [ ] Delivered rows are marked
- [ ] Notify sink prints a one-line summary with the Trigger id and Event id
