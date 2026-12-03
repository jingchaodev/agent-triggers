---
last_verified: '2026-12-02'
verifier: agent-triggers contributors
evidence:
- public_samples
- live_observed
---

# Verification: github-release-published

Full run log: [docs/verification/2026-12-02.md](../../../docs/verification/2026-12-02.md), produced by `python -m tools.live_verify`.

## Observed live

- Live 2026-12-02 against https://api.github.com/repos/cli/cli/releases (unauthenticated): 30 releases returned, 30 emitted (all stable, equal to the independent count); the newest was v2.106.0 (published 2026-11-25); a re-run was a conditional request (HTTP 304) and emitted nothing.

## Simulated or not observed

- Not observed live: a draft or pre-release (the page of 30 held none); those negatives are synthetic.
- Not observed live: a release appearing between two polls (none in the minutes the check ran).
