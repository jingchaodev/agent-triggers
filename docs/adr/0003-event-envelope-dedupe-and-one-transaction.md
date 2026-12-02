---
status: accepted
---
# One Event envelope; dedupe on (trigger, source, id); events, outbox and Cursor commit in one transaction

Every Trigger emits `{source, account, type, id, time, fields, raw_ref}`. Delivery is at-least-once: the runtime writes the Events, their outbox rows and the new Cursor in a single SQLite transaction, and the Dedupe Key makes replays harmless. The key is (trigger, source, id), not bare (source, id): writing the runtime tests showed that two Triggers matching the same message must each emit their own Event. A failed fetch commits nothing, so a Cursor can never move past an Item that has no Event. We rejected exactly-once claims and Cursor-only dedupe (a reset Cursor would re-fire everything).
