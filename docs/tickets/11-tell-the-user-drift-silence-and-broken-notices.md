# 11: Tell the user: drift, silence and broken notices

**What to build:** When a Trigger goes suspect or broken, the user gets one concise notice, not one per run.

**Blocked by:** 07 Outbox delivery: notify, command and wake-agent sinks, 10 Runtime tracks per-window stats and applies adaptive polling

**Status:** ready-for-agent

- [ ] One notice per state entry
- [ ] Notice names the Trigger and the evidence
- [ ] Silence-only condition uses wording distinct from drift
