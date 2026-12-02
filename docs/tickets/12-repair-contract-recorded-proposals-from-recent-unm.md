# 12: Repair contract: recorded proposals from recent unmatched Items

**What to build:** Given recent unmatched Items and the Samples, a Repair step returns a candidate Rule Version; tests use recorded proposals, not a live model.

**Blocked by:** 09 Health lifecycle state machine

**Status:** ready-for-agent

- [ ] Contract is model-agnostic
- [ ] Candidate is a plain Trigger fragment that passes schema
- [ ] Failure to produce a candidate counts against the retry budget
