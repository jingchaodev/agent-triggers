# Contributing a trigger

1. **Pick the most reliable method that works** (ladder in `spec/README.md`). If the Source has a native event or an RSS/JSON feed, do not write an email Trigger for it.
2. **Copy a neighbour** under `triggers/<source>/` and rename: file name = `id`, kebab-case.
3. **Write Samples first.** At least one positive and one negative, and make the negatives *near misses from the same sender* (a newsletter from the ATS, a receipt next to a failure notice). A negative from an unrelated sender proves nothing.
4. **Sanitise.** Samples must be public, synthetic or sanitised; set `provenance` per Sample. Replace names, addresses, order and tracking numbers. Email addresses may only use reserved domains (`example.com/.org/.net`, `*.example`, `*.test`, `*.invalid`) or a public service domain you list under `samples.public_sender_domains`. The tester fails otherwise. Web-page and feed Samples must be synthetic markup written in the shape you observed, or short public excerpts; never a saved copy of a page that contains personal data (`.snap` files: see spec/README.md). Never paste a real email from your inbox, even "lightly redacted": git history is permanent.
5. **Write the Prefilter** so it is cheap and selective (sender domain or local part), then the rules, then extraction.
6. **Run** `python -m tools.sample_tester triggers/<source>/<id>.yaml` until green, and `python -m pytest`.
7. **Verification block.** Start at `status: draft`. You may only mark `verified` after you ran it against the real Source and can say when and as whom (`last_verified`, `verifier`, `evidence: [live_observed]`). Write `known_failures` honestly: what it will miss, what it assumes.
8. **When a sender changes format**, do not edit the rules in place: bump `match.version`, move the old rules to `match_history` with `retired_on` and `reason`, and add a Sample for the new format with `expect_by_version`.
9. **Politeness.** For web Sources set `polite.min_interval`; prefer conditional requests. No Trigger may instruct an Action to send mail, click links or modify the Source (`read_only: true`).
10. No executable code, no secrets, no tokens, in any file.
