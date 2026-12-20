# ADR-012: Use Postgres row-level security for multi-tenant tables

Status: Accepted.

## Decision

Every tenant table gets a policy on customer_id.
