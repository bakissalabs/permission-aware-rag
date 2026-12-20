# Postmortem: tachograph-sync, 15 September 2025

Severity 1. Duration 75 minutes. 110 customers affected.

## What happened

`tachograph-sync` started failing because of a bad feature flag rollout. On-call was paged after 11 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Add a load test for this path.
