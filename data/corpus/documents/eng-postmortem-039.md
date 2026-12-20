# Postmortem: driver-scoring, 22 April 2026

Severity 1. Duration 120 minutes. 74 customers affected.

## What happened

`driver-scoring` started failing because of an expired TLS certificate on the internal load balancer. On-call was paged after 4 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Automate certificate renewal checks.
