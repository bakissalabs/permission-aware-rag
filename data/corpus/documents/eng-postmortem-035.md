# Postmortem: cold-alerts, 14 May 2026

Severity 3. Duration 25 minutes. 5 customers affected.

## What happened

`cold-alerts` started failing because of a bad feature flag rollout. On-call was paged after 4 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Document the rollback in the runbook.
