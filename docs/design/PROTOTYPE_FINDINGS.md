# Prototype findings: self-healing lifecycle

Produced with the `prototype` skill, logic branch (single-file HTML with a pure reducer, free-play buttons and five walkthrough tabs). The skill says the prototype is throwaway and should not live on the main branch. The HTML demo was used during design and is not part of the published tree; the findings and the lifted reducer are what remain.

**Question:** is the lifecycle healthy, suspect, repairing, candidate, probation, healthy / rolled back / broken complete and safe? The reducer was driven through every walkthrough from a script, since no human was available to click the demo.

**Verdict and what the prototype changed in the design:**
1. The happy path, quiet month, regression-during-probation and illegal-jump scenarios behave as intended. A candidate can only become live through a passing Backtest (candidate -> probation); there is no other route to a new Rule Version.
2. **Bug in my idea found:** my first "repairs keep failing" script used `backtest_failed` while still `repairing`, which the reducer correctly refused. Backtest can only fail from `candidate`; a proposal that never materialised fails as `proposal_failed`. The two failure signals are kept distinct.
3. **Gap found:** `suspect` has no exit unless something starts a repair; left alone it would sit there forever. Decision: the runtime confirms suspicion over N consecutive low windows (`confirm_windows`, default 2) and then requests a repair automatically; a normal window in between clears it (false-alarm path). Added to spec `health` block.
4. **Rollback counts as a used attempt**, so a repair that regresses cannot be retried indefinitely; after `max_attempts` (default 3) the Trigger goes `broken`, keeps the old Rule Version, and only a user reset leaves that state.
5. Drift signals arriving while `repairing`, `candidate` or `broken` are ignored rather than rejected, because they are expected during repair.

The validated reducer is lifted into the real module (`health.reduce`) with tests; the HTML shell stays on the branch only.
