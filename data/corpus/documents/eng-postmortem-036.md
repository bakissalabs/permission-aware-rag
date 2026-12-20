# Postmortem: geo-tiles, 20 July 2026

Severity 3. Duration 40 minutes. 5 customers affected.

## What happened

`geo-tiles` started failing because of a cloud provider zone outage. On-call was paged after 11 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Document the rollback in the runbook.
