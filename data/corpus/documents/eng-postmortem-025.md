# Postmortem: tachograph-sync, 27 March 2026

Severity 3. Duration 40 minutes. 2 customers affected.

## What happened

`tachograph-sync` started failing because of a DNS change that was not propagated. On-call was paged after 2 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Automate certificate renewal checks.
