# ADR-001: Use Postgres for telemetry rollups

Status: Accepted.

## Decision

Hourly rollups move from the warehouse to Postgres with declarative partitioning.
