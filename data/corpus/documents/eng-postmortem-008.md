# Postmortem: feature-flags, 20 March 2025

Severity 1. Duration 240 minutes. 70 customers affected.

## What happened

`feature-flags` started failing because of a cloud provider zone outage. On-call was paged after 6 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Add a load test for this path.
