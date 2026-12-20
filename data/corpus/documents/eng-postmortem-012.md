# Postmortem: billing, 7 August 2025

Severity 1. Duration 240 minutes. 18 customers affected.

## What happened

`billing` started failing because of a memory leak in the JSON parser upgrade. On-call was paged after 11 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Add a load test for this path.
