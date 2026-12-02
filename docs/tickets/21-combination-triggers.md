# 21: Combination Triggers

**What to build:** A Trigger can fire when specified other Triggers' Events line up within a window.

**Blocked by:** 20 Absence Triggers inside the runtime

**Status:** done-in-draft

- [x] `a_and_b` within a window (order any or a_first) and `a_and_not_b`, with `where` filters and split correlation keys
- [x] Window semantics documented (spec/README.md)
- [ ] N-way all-of / any-of over three or more Event types (ticket 25)
- [ ] Hour-level overlap rather than same-date correlation (ticket 25)
