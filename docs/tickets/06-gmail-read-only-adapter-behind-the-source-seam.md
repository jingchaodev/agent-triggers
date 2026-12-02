# 06: Gmail read-only adapter behind the Source seam

**What to build:** The same email Triggers run against a real Gmail mailbox using read-only access, with history-id Cursor, with no change to Triggers.

**Blocked by:** 03 Runtime: run an email Trigger over a local folder, dedupe, emit Events, advance Cursor

**Status:** ready-for-agent

- [ ] Adapter passes the same adapter contract tests as the folder adapter
- [ ] Never sends, labels or modifies mail
- [ ] Credentials come from the Consumer, never from the repo
