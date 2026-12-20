# Postmortem: reports, 7 June 2026

Severity 1. Duration 240 minutes. 82 customers affected.

## What happened

`reports` started failing because of a bad feature flag rollout. On-call was paged after 4 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Document the rollback in the runbook.
