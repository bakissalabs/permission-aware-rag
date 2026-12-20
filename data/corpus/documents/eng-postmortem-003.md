# Postmortem: box-provisioning, 18 March 2026

Severity 1. Duration 75 minutes. 30 customers affected.

## What happened

`box-provisioning` started failing because of a cloud provider zone outage. On-call was paged after 2 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Automate certificate renewal checks.
