# 09: Health lifecycle state machine

**What to build:** Health moves only through legal transitions (healthy, suspect, repairing, candidate, probation, broken) as validated in the prototype.

**Blocked by:** 08 Match Rate and Drift detection over a window

**Status:** done-in-draft

- [x] Illegal transitions are rejected
- [x] Probation regression rolls back to previous Rule Version
- [x] Retry budget exhaustion ends in broken
