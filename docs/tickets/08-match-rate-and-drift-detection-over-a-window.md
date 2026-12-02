# 08: Match Rate and Drift detection over a window

**What to build:** Given recent Items, the drift checker says whether a Trigger's Match Rate fell below its baseline, and refuses to judge on too few Items.

**Blocked by:** 02 Email Items: parse messages and match with Positive/Negative Samples

**Status:** done-in-draft

- [x] Healthy window reports ok
- [x] Subject-format change reports drift
- [x] Too few Items reports insufficient-data
- [x] Declared quiet period is not drift
