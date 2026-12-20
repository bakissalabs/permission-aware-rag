# Postmortem: rate-limiter, 13 August 2025

Severity 3. Duration 12 minutes. 1 customers affected.

## What happened

`rate-limiter` started failing because of a DNS change that was not propagated. On-call was paged after 11 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Document the rollback in the runbook.
