---
last_verified: '2026-12-02'
verifier: agent-triggers contributors
evidence:
- synthetic_samples
- live_observed
---

# Verification: job-posting-new

Full run log: [docs/verification/2026-12-02.md](../../../docs/verification/2026-12-02.md), produced by `python -m tools.live_verify`.

## Observed live

- Live 2026-12-02 against the public Greenhouse job-board API (https://boards-api.greenhouse.io/v1/boards/greenhouse/jobs): baseline stored 19 posting ids (equal to the response) and emitted nothing; a re-check (HTTP 304) emitted nothing.

## Simulated or not observed

- SIMULATED, not observed: the board did not change during the check. The positive path removed one real engineering posting id from the stored baseline (1 event, summary 'New posting: Senior Software Engineer (Argentina)'); removing a non-engineering id emitted nothing. A real new posting has not been seen.
