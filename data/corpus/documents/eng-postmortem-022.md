# Postmortem: fuel-cards, 12 September 2026

Severity 3. Duration 12 minutes. 2 customers affected.

## What happened

`fuel-cards` started failing because of a full disk on the message broker. On-call was paged after 11 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Add a load test for this path.
