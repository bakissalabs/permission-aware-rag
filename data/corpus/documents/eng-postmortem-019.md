# Postmortem: auth, 30 November 2025

Severity 3. Duration 12 minutes. 1 customers affected.

## What happened

`auth` started failing because of a bad feature flag rollout. On-call was paged after 6 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Add a load test for this path.
