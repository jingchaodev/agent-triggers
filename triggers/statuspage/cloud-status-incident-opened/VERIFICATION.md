---
last_verified: '2026-12-02'
verifier: agent-triggers contributors
evidence:
- synthetic_samples
- public_samples
- live_observed
---

# Verification: cloud-status-incident-opened

Full run log: [docs/verification/2026-12-02.md](../../../docs/verification/2026-12-02.md), produced by `python -m tools.live_verify`.

## Observed live

- Live 2026-12-02 against https://www.githubstatus.com/history.rss (Statuspage): rule v2 emitted the 1 open incident (newest status Update) and none of 24 resolved ones, equal to an independent first-status-word recount; a re-run emitted nothing (HTTP 304). Rule v1 matched 0 on the same feed, so it was retired (see match_history). A second feed (discordstatus.com, all resolved) emitted nothing.

## Simulated or not observed

- Not observed live: an incident passing through Investigating or Identified; the open one seen was in a generic Update state. Those words are covered by synthetic samples only.
