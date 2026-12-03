---
last_verified: '2026-12-02'
verifier: agent-triggers contributors
evidence:
- synthetic_samples
- live_observed
---

# Verification: terms-of-service-changed

Full run log: [docs/verification/2026-12-02.md](../../../docs/verification/2026-12-02.md), produced by `python -m tools.live_verify`.

## Observed live

- Live 2026-12-02 against https://www.mozilla.org/en-US/about/legal/terms/mozilla/: baseline recorded a hash and emitted nothing; a re-check was a conditional request (HTTP 304) with an unchanged hash and no event.

## Simulated or not observed

- SIMULATED, not observed: the page did not change during the check. The positive path was exercised on the live HTML with one sentence added, run through the adapter against the real stored baseline (1 event); a change confined to <script> contents emitted nothing. A real edit of this page has not been seen.
