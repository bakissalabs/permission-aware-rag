# Postmortem: tachograph-sync, 11 July 2025

Severity 3. Duration 40 minutes. 0 customers affected.

## What happened

`tachograph-sync` started failing because of a bad feature flag rollout. On-call was paged after 6 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Automate certificate renewal checks.
