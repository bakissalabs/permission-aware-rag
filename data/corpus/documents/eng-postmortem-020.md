# Postmortem: search, 1 March 2025

Severity 1. Duration 240 minutes. 65 customers affected.

## What happened

`search` started failing because of a schema migration that locked a large table. On-call was paged after 4 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Add a load test for this path.
