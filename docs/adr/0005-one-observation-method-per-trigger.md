---
status: accepted
---
# A Trigger declares exactly one Observation Method; the Fallback Ladder is expressed as sibling Triggers

The ladder (native event, email, feed, list diff, content hash, browser) is a ranking, not a runtime strategy chain. Each Trigger names one method; its Reliability Tier is derived from the method. Alternatives for the same real-world event are separate Triggers sharing the same Event `type` and linked by an `alternatives` list. This keeps health, Drift and Verification per-method and avoids a Trigger whose behaviour depends on which rung happened to work today. Rejected: one Trigger with an ordered list of methods and runtime fallback.
