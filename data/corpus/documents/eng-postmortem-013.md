# Postmortem: search, 6 May 2026

Severity 3. Duration 25 minutes. 1 customers affected.

## What happened

`search` started failing because of a full disk on the message broker. On-call was paged after 11 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Document the rollback in the runbook.
