# Postmortem: firmware-updates, 4 June 2026

Severity 1. Duration 120 minutes. 31 customers affected.

## What happened

`firmware-updates` started failing because of a cloud provider zone outage. On-call was paged after 2 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Document the rollback in the runbook.
