---
last_verified: '2026-12-02'
verifier: agent-triggers contributors
evidence:
- synthetic_samples
- live_observed
---

# Verification: github-advisory-critical-published

Full run log: [docs/verification/2026-12-02.md](../../../docs/verification/2026-12-02.md), produced by `python -m tools.live_verify`.

## Observed live

- Live 2026-12-02 (see docs/verification/2026-12-02.md): through the polite fetcher the real feed returned 917 entries; the Trigger emitted 125, equal to an independent ElementTree recount of critical or high, non-malware entries; every Event was critical or high; a re-run was a conditional request (HTTP 304) and emitted nothing. First-run baseline emitted nothing.

## Simulated or not observed

- Not observed: a brand-new advisory appearing between two live polls (the real feed gained none in the minutes the check ran). Incremental behaviour is covered by the adapter's unit tests.
