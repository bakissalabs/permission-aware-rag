# Postmortem: web-app, 3 September 2026

Severity 3. Duration 40 minutes. 4 customers affected.

## What happened

`web-app` started failing because of a full disk on the message broker. On-call was paged after 6 minutes.

## Actions

- Add an alert on the leading signal, not only on errors.
- Automate certificate renewal checks.
