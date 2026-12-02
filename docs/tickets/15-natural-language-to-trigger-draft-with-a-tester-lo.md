# 15: Natural-language to Trigger draft with a tester loop

**What to build:** A user describes what they want to be woken for; the generator proposes a Trigger plus synthetic Samples, iterates against the tester, and shows a backtest before enabling.

**Blocked by:** 13 Backtest runner for candidate Rule Versions

**Status:** ready-for-agent

- [ ] Output passes schema
- [ ] Contains at least one near-miss Negative Sample
- [ ] Never contains real addresses from the user's mailbox
- [ ] Budget estimate shown before enabling
