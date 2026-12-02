# 14: Swap, probation and rollback

**What to build:** An accepted candidate becomes current with the previous version retained; a regression during probation restores it and notifies the user.

**Blocked by:** 13 Backtest runner for candidate Rule Versions, 10 Runtime tracks per-window stats and applies adaptive polling

**Status:** ready-for-agent

- [ ] Previous version is retained in the file history
- [ ] Rollback is one step
- [ ] User is notified on swap and on rollback
