# Runbook: web-app

`web-app` customer web front end. It runs as 4 replicas in the `prod-eu-west` cluster, behind the internal load balancer.

## Dashboards and alerts

- Error rate above 2% for 5 minutes pages the on-call engineer.
- p95 latency above 500 ms opens a ticket.

## Common fixes

- Restart: `kubectl rollout restart deploy/web-app -n prod`.
- Database connections exhausted: check for long transactions first, then raise the pool size in the service config.
- Backlog growing: scale out with `kubectl scale`, never above 12 replicas.
