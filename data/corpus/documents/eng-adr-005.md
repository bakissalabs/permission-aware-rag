# ADR-005: One Postgres database per service

Status: Accepted.

## Decision

Services never share a database; they talk over APIs or events.
