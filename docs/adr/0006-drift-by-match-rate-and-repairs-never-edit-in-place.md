---
status: accepted
---
# Drift is detected from Match Rate; a Repair is a proposal that must pass Backtest before it replaces anything

Parse failures on email do not raise errors, they just stop matching, so Drift is judged by Match Rate against a recorded baseline over a window with enough Items (and by `expected_silence` for absence). A Repair (LLM-generated Rule Version) is never applied in place: it becomes a candidate, is Backtested on all Samples plus recent unmatched Items, then swapped in with the previous Rule Version retained and a probation period during which a regression rolls it back. Validated with a throwaway logic prototype (see docs/design/PROTOTYPE_FINDINGS.md). Cost: slower repair and extra state; benefit: an LLM mistake cannot silently start spamming or silently stay blind.
