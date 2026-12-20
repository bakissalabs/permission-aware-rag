# Postmortem: driver-scoring, 30 October 2026

Severity 1. Duration 75 minutes. 108 customers affected.

## What happened

`driver-scoring` started failing because of an expired TLS certificate on the internal load balancer. On-call was paged after 6 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Document the rollback in the runbook.
