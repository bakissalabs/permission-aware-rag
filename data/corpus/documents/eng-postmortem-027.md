# Postmortem: billing, 21 February 2025

Severity 3. Duration 12 minutes. 2 customers affected.

## What happened

`billing` started failing because of a memory leak in the JSON parser upgrade. On-call was paged after 6 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Automate certificate renewal checks.
