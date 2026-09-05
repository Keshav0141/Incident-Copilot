# Connection Refused Runbook

## Overview
`Connection refused` indicates the target process is not listening, is overloaded, or was evicted. Frequent targets include postgres (`:5432`), redis (`:6379`), and internal services (`:8080`/`:8081`). Variants include `Connection reset by peer` and `could not translate host name`.

## Postgres
`remaining connection slots are reserved` or `too many connections for role 'payments'` means `max_connections` is too low for the aggregate pool sizes across services. Check:

```sql
SHOW max_connections; -- default 100
SELECT count(*) FROM pg_stat_activity;
```

Mitigations:

- Raise `max_connections` to 200 if aggregate pools exceed 100.
- Reduce per-service pool sizes (see `db-timeout.md#pool-tuning`).
- Ensure DNS: `could not translate host name "db-primary"` indicates a Service discovery or DNS propagation issue — verify CoreDNS and service endpoints.

## Redis Failover
Redis down (OOM kill, eviction) yields `Connection refused to redis.internal:6379 — cannot fetch session`. Auth sessions break when this happens. Deploy Redis Sentinel or Cluster with automatic failover. Configure client with sentinel endpoints:

```yaml
redis:
  sentinel:
    master: mymaster
    nodes: redis-sentinel:26379
```

Add fallback: if redis is unavailable, read session from postgres (slower but available). Test failover with `redis-cli -p 26379 sentinel failover mymaster`.

## Service-to-Service
`Connection refused to payment-service at payment.internal:8081 — health check failing` or `Connection reset by peer` from `inventory-service` at `:8080` indicates the downstream is unhealthy or rolling. Check:

- Pod readiness: `kubectl get pods -l app=inventory-service`
- Health endpoint: `curl http://inventory.internal:8080/health`
- Add circuit breaker between callers (order -> inventory, order -> payment). Open the breaker at 50% failure over 30s and fail fast rather than queuing.

## Network
Verify SecurityGroups / NetworkPolicies allow egress on the target port. A host translation failure is often a stale DNS cache — restart the client pod or flush nscd.
