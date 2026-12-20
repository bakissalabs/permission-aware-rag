# Postmortem: telemetry-ingest, 10 June 2026

Severity 1. Duration 75 minutes. 85 customers affected.

## What happened

`telemetry-ingest` started failing because of a full disk on the message broker. On-call was paged after 4 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Add a load test for this path.
