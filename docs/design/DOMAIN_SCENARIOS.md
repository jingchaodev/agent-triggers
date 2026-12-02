# Domain stress-test scenarios

Produced with the `domain-modeling` skill ("discuss concrete scenarios", "sharpen fuzzy language", "challenge against the glossary"). The skill is interactive; these are the scenarios used to stress-test the model, each with the answer chosen and the glossary/ADR it shaped. Remaining disagreements belong in OPEN_QUESTIONS.md.

1. **The same recruiter email arrives twice (forwarded + original).** Is it one Event or two? -> Two Items, one Event only if they share a source-assigned id. A forward has a new message id, so it is a second Event; we do not content-dedupe in v1. (Dedupe Key = (trigger, source, id); ADR 0003, amended after a runtime test showed bare (source, id) would swallow a second Trigger's Event.)
2. **A Nexus-style status email changes its subject from "Your application status has changed" to "Update on your application".** Does the Trigger error? -> No: nothing errors, Match Rate quietly falls. That is why Drift is defined by Match Rate, not by failure. (ADR 0006.)
3. **A quiet month: no emails at all from that sender.** Drift or silence? -> Silence is not Drift. A Trigger may declare `expected_silence`; Match Rate is only judged over a window with at least N Prefilter-passing Items.
4. **Repair proposes a Rule Version that also matches the marketing email.** -> Backtest runs the candidate over the Negative Samples; any newly matched Negative Sample rejects the Repair.
5. **A GitHub release is published, then edited to mark pre-release.** Same Event or new? -> Same Dedupe Key (release id), so no second Event; the edit is a v2 concern (update events) and is listed as out of scope.
6. **"Order confirmed" email but no "shipped" email for 3 days.** Which Trigger owns this? -> An Absence Trigger anchored on the order-confirmation Event type; it observes Events, not a Source. This is why Absence/Combination Triggers have no Source of their own.
7. **Two Triggers (email and RSS) both detect the same cloud outage.** -> They emit Events with the same `type` but different ids; the Consumer decides whether to merge. Triggers do not know about each other except through Combination Triggers.
8. **Someone contributes a Trigger whose sample is a real email from their inbox.** -> Rejected by the Provenance rule and the tester's address lint; Samples must be public, synthetic or sanitised.
9. **Is "notify me" an Action or a different thing than "run a skill"?** -> Both are Actions; notify is the default and needs no skill name.
10. **Health vs Verification "status".** The word status was used for both. -> Verification has a `status` (draft, verified, stale, broken) in the spec file and is a human claim; Health is runtime state per Trigger Instance and never lives in the spec.
