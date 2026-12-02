# 13: Backtest runner for candidate Rule Versions

**What to build:** A candidate is rejected if it misses any Positive Sample or matches any Negative Sample, and its diff against recent unmatched Items is shown.

**Blocked by:** 12 Repair contract: recorded proposals from recent unmatched Items, 02 Email Items: parse messages and match with Positive/Negative Samples

**Status:** ready-for-agent

- [ ] Newly matched Negative Sample rejects the candidate
- [ ] Report lists which recent Items would now match
