# Postmortem: fuel-cards, 25 October 2026

Severity 3. Duration 12 minutes. 5 customers affected.

## What happened

`fuel-cards` started failing because of a memory leak in the JSON parser upgrade. On-call was paged after 4 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Automate certificate renewal checks.
