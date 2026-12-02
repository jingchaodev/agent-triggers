---
status: accepted
---
# Triggers are declarative YAML, never executable code

A Trigger is data: an observation method, Match Rules built from a small fixed operator set, field extraction by named regex, and an Action binding. Contributions can therefore be reviewed, linted and sandboxed like Sigma rules. We rejected RSSHub-style code routes (more powerful, but every contribution becomes a supply-chain risk and cannot be regenerated or backtested by an LLM safely) and CEL/Liquid expressions (see ADR 0008).

## Consequences
Sources needing real logic (pagination, auth, JS rendering) are served by built-in Observation Method adapters in runtimes, parameterised from the spec, not by contributor code.
