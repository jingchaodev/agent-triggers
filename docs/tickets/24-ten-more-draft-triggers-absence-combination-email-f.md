# 24: Ten more draft Triggers

**What to build:** Ten Triggers across absence, combination, email, feed, list diff and content hash, each with positive and near-miss negative Samples and honest Verification blocks.

**Blocked by:** 18, 20, 21, 22

**Status:** done-in-draft

- [x] application-no-response, backup-success-missing (absence)
- [x] payment-failed-not-recovered, flight-change-calendar-conflict (combination)
- [x] new-device-login, free-trial-ending, tax-form-1099-ready (email)
- [x] github-advisory-critical-published (Atom feed), job-posting-new (list diff), terms-of-service-changed (content hash)
- [ ] Upstream Triggers for the Events the derived ones consume (job.application_submitted, job.response_received, backup.succeeded, billing.payment_succeeded, calendar.event_scheduled)
