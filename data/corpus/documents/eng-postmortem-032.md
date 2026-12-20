# Postmortem: tachograph-sync, 27 January 2025

Severity 1. Duration 240 minutes. 108 customers affected.

## What happened

`tachograph-sync` started failing because of a cloud provider zone outage. On-call was paged after 4 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Automate certificate renewal checks.
