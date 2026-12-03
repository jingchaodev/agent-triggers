---
name: new-device-login
description: Fires on account-security email saying a new device or unrecognised location signed in. Useful for anyone who wants to spot account takeover quickly; one-time codes and security tips stay silent.
source: email
tags:
- security
- accounts
- email
---

# New device or unrecognised sign-in

## What it observes

Fires on account-security mail saying a new device or an unrecognised location signed in. One-time codes, security tips and marketing that merely mention devices do not fire.

Email messages in a mailbox the user connects (read-only). Each message is one Item with sender, subject and body fields.

## How it decides

A cheap pre-filter runs first; an Item must pass it:

- `from_addr` matches the pattern `(?i)^(security|no-?reply|alerts?|accounts?|notifications?|verify)@`

Rule version 1 (in `rules.yaml`) fires when:

- all of:
  - `subject` matches the pattern `(?i)(new[- ](device|sign-?in|login|browser)|(unrecogni[sz]ed|unfamiliar|unknown) (device|sign-?in|login|browser|location)|sign-?in (from|on) a new|someone (signed|logged) in)`
  - NOT:
    - `subject` matches the pattern `(?i)(verification code|one-time|passcode|security code|sign-?in code|tips|how to|turn on|newsletter)`

Fields extracted for the Event: `device`, `location`, `ip`.

## False positives

Near misses it must stay silent on (each is a negative sample):

- one-time sign-in code, not a new-device notice (`samples/negative/sign-in-code.eml`)
- security tips that mention new-device alerts (near miss) (`samples/negative/device-tips.eml`)
- marketing with the words new device from a non-security sender (Prefilter) (`samples/negative/product-launch.eml`)

## Known failures

- Prefilter by sender local part misses services that send from a person or from support@.
- Services that notify only by app push or SMS are not covered.
- Non-English security mail is not covered.
- The device, location and ip lines assume a Key: value layout; other layouts emit no extracted fields (the Event still fires).
