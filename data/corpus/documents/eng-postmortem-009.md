# Postmortem: geo-tiles, 6 June 2026

Severity 1. Duration 120 minutes. 31 customers affected.

## What happened

`geo-tiles` started failing because of a bad feature flag rollout. On-call was paged after 6 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Automate certificate renewal checks.
