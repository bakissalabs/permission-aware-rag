# Postmortem: audit-log, 29 August 2026

Severity 3. Duration 12 minutes. 1 customers affected.

## What happened

`audit-log` started failing because of a schema migration that locked a large table. On-call was paged after 2 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Document the rollback in the runbook.
