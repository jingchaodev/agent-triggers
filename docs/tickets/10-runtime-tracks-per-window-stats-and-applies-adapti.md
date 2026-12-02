# 10: Runtime tracks per-window stats and applies adaptive polling

**What to build:** The runtime records per-run Prefilter-pass and match counts, calls the drift check after each run, and uses backoff with jitter between polls.

**Blocked by:** 03 Runtime: run an email Trigger over a local folder, dedupe, emit Events, advance Cursor, 08 Match Rate and Drift detection over a window

**Status:** in-progress

- [ ] Stats survive restarts
- [ ] Empty runs lengthen the delay up to the cap; a match resets it
- [ ] Delay never below the polite minimum
