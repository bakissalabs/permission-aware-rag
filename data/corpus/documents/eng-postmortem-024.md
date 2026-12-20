# Postmortem: support-portal, 20 August 2026

Severity 3. Duration 40 minutes. 1 customers affected.

## What happened

`support-portal` started failing because of a bad feature flag rollout. On-call was paged after 4 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Document the rollback in the runbook.
