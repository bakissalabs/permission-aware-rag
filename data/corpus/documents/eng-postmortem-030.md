# Postmortem: mobile-bff, 19 February 2025

Severity 3. Duration 40 minutes. 3 customers affected.

## What happened

`mobile-bff` started failing because of a DNS change that was not propagated. On-call was paged after 4 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Automate certificate renewal checks.
