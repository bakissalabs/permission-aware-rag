# Postmortem: auth, 14 March 2026

Severity 3. Duration 12 minutes. 2 customers affected.

## What happened

`auth` started failing because of a DNS change that was not propagated. On-call was paged after 11 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Automate certificate renewal checks.
