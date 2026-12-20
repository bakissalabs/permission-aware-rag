# Postmortem: geo-tiles, 29 July 2025

Severity 1. Duration 240 minutes. 98 customers affected.

## What happened

`geo-tiles` started failing because of a DNS change that was not propagated. On-call was paged after 4 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Add a load test for this path.
