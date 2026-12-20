# Postmortem: webhooks, 16 November 2026

Severity 1. Duration 120 minutes. 95 customers affected.

## What happened

`webhooks` started failing because of a memory leak in the JSON parser upgrade. On-call was paged after 4 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Add a load test for this path.
