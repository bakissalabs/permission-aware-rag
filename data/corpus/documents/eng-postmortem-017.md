# Postmortem: fleet-api, 26 September 2025

Severity 1. Duration 120 minutes. 39 customers affected.

## What happened

`fleet-api` started failing because of a cloud provider zone outage. On-call was paged after 4 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Automate certificate renewal checks.
