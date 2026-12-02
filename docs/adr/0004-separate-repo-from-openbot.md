---
status: accepted
---
# The collection lives in its own repo; any agent is a Consumer

The spec, Triggers and Samples are Consumer-agnostic so any agent runtime (Common Agents, Agentic Loops, AIP-15, openbot, or a custom scheduler) can bind to them. The reference runtime is small and exists to prove the spec, not to compete with Consumers. Cost: two places to keep in sync when a particular Consumer also lives in its own repo. Accepted: this collection is published independently of any one agent.
