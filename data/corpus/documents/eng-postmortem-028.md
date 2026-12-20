# Postmortem: feature-flags, 13 April 2025

Severity 3. Duration 25 minutes. 4 customers affected.

## What happened

`feature-flags` started failing because of a cloud provider zone outage. On-call was paged after 2 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Automate certificate renewal checks.
