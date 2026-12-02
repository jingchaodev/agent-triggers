---
status: accepted
---
# The reference runtime is Python + SQLite and is deliberately thin

The spec is normative; the runtime proves it and runs the Samples in CI. Python+SQLite gives zero-infra, transactional Cursor+Event writes (ADR 0003) and a one-file store. Not a recommendation for production fleets (Inngest/Temporal/Hatchet-style durable runtimes are better there); the Source adapter seam exists so such runtimes can reuse the Triggers.
