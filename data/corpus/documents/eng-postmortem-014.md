# Postmortem: route-optimizer, 23 July 2025

Severity 1. Duration 120 minutes. 87 customers affected.

## What happened

`route-optimizer` started failing because of a schema migration that locked a large table. On-call was paged after 4 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Automate certificate renewal checks.
