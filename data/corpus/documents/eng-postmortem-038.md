# Postmortem: notifications, 23 October 2026

Severity 1. Duration 240 minutes. 70 customers affected.

## What happened

`notifications` started failing because of a cloud provider zone outage. On-call was paged after 11 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Add a load test for this path.
