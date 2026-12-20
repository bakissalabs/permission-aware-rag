# Postmortem: fuel-cards, 21 July 2025

Severity 1. Duration 75 minutes. 8 customers affected.

## What happened

`fuel-cards` started failing because of a memory leak in the JSON parser upgrade. On-call was paged after 6 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Automate certificate renewal checks.
