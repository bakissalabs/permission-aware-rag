# ADR-008: Keep secrets in the vault, never in env files

Status: Accepted.

## Decision

Services read secrets at start from the vault agent.
