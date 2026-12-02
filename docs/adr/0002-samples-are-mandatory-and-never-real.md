---
status: accepted
---
# Every Trigger ships positive and negative Samples, and Samples are never private data

A Trigger without at least one Positive and one Negative Sample fails validation. Samples must be public, synthetic or sanitised (Provenance recorded per Sample), and the sample tester rejects email addresses outside reserved domains unless the spec explicitly lists a public sender domain. This is surprising overhead for a recipe repo, but Samples are what make regression tests, Backtest of Repairs, and contributor review possible, and the repo is public by intent so a leaked mailbox is irreversible.

## Considered options
Optional samples (rejected: untestable recipes rot silently); real redacted mail (rejected: redaction mistakes are permanent in git history).
