# Postmortem: geo-tiles, 30 May 2026

Severity 1. Duration 240 minutes. 60 customers affected.

## What happened

`geo-tiles` started failing because of a memory leak in the JSON parser upgrade. On-call was paged after 11 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Automate certificate renewal checks.
