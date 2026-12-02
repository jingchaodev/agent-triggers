# 18: Feed adapter with polite live fetching

**What to build:** RSS/Atom Triggers run against a live URL honouring conditional requests and the polite interval.

**Blocked by:** 03 Runtime: run an email Trigger over a local folder, dedupe, emit Events, advance Cursor

**Status:** in-progress

- [x] RSS 2.0 and Atom parsing, whole feeds, Cursor and optional baseline (done in draft; `FeedSource` with an injected fetch)
- [ ] Live HTTP fetch behind the injected function, using conditional requests (ETag / If-Modified-Since)
- [ ] Respects minimum interval and robots notes
- [x] Same adapter contract tests as other adapters
