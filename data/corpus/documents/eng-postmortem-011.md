# Postmortem: eta-predictor, 13 February 2025

Severity 3. Duration 12 minutes. 2 customers affected.

## What happened

`eta-predictor` started failing because of a retry storm after a dependency timed out. On-call was paged after 11 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Automate certificate renewal checks.
