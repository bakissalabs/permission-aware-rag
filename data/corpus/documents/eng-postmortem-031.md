# Postmortem: route-optimizer, 23 August 2026

Severity 1. Duration 240 minutes. 67 customers affected.

## What happened

`route-optimizer` started failing because of a DNS change that was not propagated. On-call was paged after 11 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Add a load test for this path.
