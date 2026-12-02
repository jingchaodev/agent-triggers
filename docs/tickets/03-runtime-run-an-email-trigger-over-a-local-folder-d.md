# 03: Runtime: run an email Trigger over a local folder, dedupe, emit Events, advance Cursor

**What to build:** Running the reference runtime twice over the same folder emits each Event once; adding one new message emits exactly one new Event; a failing fetch changes nothing.

**Blocked by:** 02 Email Items: parse messages and match with Positive/Negative Samples

**Status:** done-in-draft

- [x] Second run emits zero Events
- [x] Cursor reset still emits zero (Dedupe Key)
- [x] Source failure commits no Events and no Cursor move
- [x] Outbox rows exist for each Event
