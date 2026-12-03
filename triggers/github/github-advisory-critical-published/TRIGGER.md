---
name: github-advisory-critical-published
description: Fires when GitHub publishes a new critical or high severity security advisory (malware-in-package notices excluded). Useful for developers and security teams who want early warning about vulnerable dependencies.
source: github
status: verified
tags:
- security
- vulnerabilities
- feed
---

# Critical or high security advisory published

## What it observes

Fires on a new critical or high severity entry in the GitHub Security Advisory Atom feed. Malware-in-package advisories (CWE-506 or a 'Malware in' title), which dominate the feed, and moderate or low severity entries do not fire. Narrow it with an ecosystem or package rule for your own stack.

Entries of an RSS or Atom feed at `https://github.com/security-advisories.atom`. Each entry is one Item (title, summary, link, guid, published time).

## How it decides

Rule version 1 (in `rules.yaml`) fires when:

- all of:
  - `summary` matches the pattern `Severity: (critical|high)\b`
  - NOT:
    - `summary` matches the pattern `CWE-506`
  - NOT:
    - `title` matches the pattern `\] Malware in`

Fields extracted for the Event: `ghsa`, `severity`, `package`, `ecosystem`, `fixed_in`.

## False positives

Near misses it must stay silent on (each is a negative sample):

- critical malware-in-package entry (CWE-506) must not fire (`samples/negative/malware-critical.xml`)
- moderate and low entries only (`samples/negative/moderate-only.xml`)

## Known failures

- The sample files are synthetic entries written in the observed feed shape, not captured entries.
- An advisory updated after publication is not emitted again: Events are deduplicated by advisory id and ordered by publication time.
- Severity is read from the first affected-package block; advisories with mixed severities per package report the first one.
- The feed is capped at roughly the 900 newest advisories (about 4 MB per full fetch); a long outage can miss entries.
- Alternative signal not implemented here: the REST advisories endpoint as a json_item source.
