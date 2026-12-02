# 22: List-diff and content-hash observation methods

**What to build:** Pages with no feed can be observed by id-diff of a list or a hash of a selected region, with ignore rules for noise.

**Blocked by:** 18 Feed adapter with polite live fetching

**Status:** done-in-draft

- [x] Noise ignore list
- [x] Hash change on ignored region does not fire
- [x] Number extracted from the content, with delta and a rule threshold
- [x] A page whose layout stops matching fails loudly and commits nothing
- [ ] Live fetching (ticket 18)
