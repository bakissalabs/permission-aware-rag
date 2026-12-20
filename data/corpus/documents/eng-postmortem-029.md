# Postmortem: support-portal, 30 March 2026

Severity 1. Duration 120 minutes. 98 customers affected.

## What happened

`support-portal` started failing because of a bad feature flag rollout. On-call was paged after 2 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Automate certificate renewal checks.
