# Postmortem: audit-log, 4 December 2025

Severity 1. Duration 75 minutes. 46 customers affected.

## What happened

`audit-log` started failing because of a full disk on the message broker. On-call was paged after 11 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Automate certificate renewal checks.
