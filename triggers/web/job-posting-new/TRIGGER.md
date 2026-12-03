---
name: job-posting-new
description: Fires when a company's job board shows a new posting whose title matches the roles you care about. Useful for job seekers watching specific employers.
source: web
status: verified
tags:
- jobs
- web
- list-diff
---

# New job posting on a careers page

## What it observes

Fires when a careers board (a Greenhouse job-board JSON list) shows a posting that was not there before and its title looks like a role of interest. The first run only records the current postings. Removed postings, reordering and unrelated roles do not fire. Edit the title rule for the roles you want.

The rows of a list at `https://boards-api.greenhouse.io/v1/boards/{board}/jobs`. A row whose id has not been seen before is one Item; removed or reordered rows are not.

## How it decides

Rule version 1 (in `rules.yaml`) fires when:

- all of:
  - `title` matches the pattern `(?i)\b(engineer|developer|designer|analyst|scientist)\b`
  - NOT:
    - `title` matches the pattern `(?i)\b(intern|internship)\b`

## False positives

Near misses it must stay silent on (each is a negative sample):

- same postings (`samples/negative/no-change.snap`)
- a posting disappeared (`samples/negative/role-removed.snap`)
- new posting that fails the title rule (`samples/negative/unrelated-new-role.snap`)
- new internship excluded by the title rule (near miss) (`samples/negative/new-internship.snap`)

## Known failures

- The JSON mode reads the Greenhouse job-board API shape (a jobs list with id, title, location.name); other applicant systems need their own url_template/array_path/id_field, and a page with no jobs array fails loudly.
- HTML careers pages (no JSON API) still need the regex list_diff mode with an item_regex tied to that page's markup, or the browser method, which is not implemented.
- Postings are identified by their numeric id; a role reposted under a new id fires again.
- Samples are synthetic boards in the Greenhouse JSON shape, not any real employer's data.
