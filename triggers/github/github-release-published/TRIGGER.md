---
name: github-release-published
description: Fires when a GitHub repository publishes a stable release (not a draft or pre-release). Useful for developers and operators who track upstream tools or dependencies.
source: github
status: verified
tags:
- github
- releases
- software
---

# GitHub release published

## What it observes

Fires when a repository publishes a stable release (not a draft, not a pre-release), observed through the public releases JSON list.

Elements of a JSON list at `https://api.github.com/repos/{owner}/{repo}/releases`. Each element is one Item; its `id` is the id.

## How it decides

Rule version 1 (in `rules.yaml`) fires when:

- all of:
  - `draft` equals `False`
  - `prerelease` equals `False`

Fields extracted for the Event: `version`.

## False positives

Near misses it must stay silent on (each is a negative sample):

- same shape with prerelease=true (`samples/negative/prerelease.json`)
- unpublished draft (`samples/negative/draft.json`)

## Known failures

- Edits to an already-published release (e.g. later marked pre-release) are not re-emitted.
- The unauthenticated GitHub API allows 60 requests per hour per IP; conditional requests that return 304 do not count against it, but a shared IP can still hit the limit (the fetcher honours Retry-After).
