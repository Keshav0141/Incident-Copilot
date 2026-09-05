# Database and Gateway Timeout Runbook

## Overview
Timeouts occur when a downstream dependency (database, external gateway, or internal service) does not respond within the configured window. Common symptoms include `Timeout`, `ReadTimeout`, `statement timeout`, and `connection timed out` in logs.

## Retry Policy
Configure retries with exponential backoff and jitter to avoid thundering herds. For external gateways (e.g., Stripe), use at least 3 attempts with base delay 200ms, multiplier 2, and jitter +/- 50ms. Example:

```yaml
retry:
  max_attempts: 3
  base_delay_ms: 200
  backoff_multiplier: 2
  jitter: true
```

Always make handlers idempotent before enabling retries (see `payment-service` idempotency key handling — duplicate charge collision on order #8871).

## Pool Tuning
HikariPool exhaustion manifests as `Waited 30s for connection, pool exhausted` or `Connection is not available, request timed out`. Mitigations:

- Increase `maximumPoolSize` from 20 to 40 for high-concurrency services.
- Set `connectionTimeout` to 3000ms and `idleTimeout` to 10m.
- Enable leak detection: `leakDetectionThreshold=2000`.
- Monitor `active` vs `idle` connections; alert if `idle==0` for >5m.

Slow queries exacerbate pool exhaustion. A statement timeout of 5000ms on `SELECT ... FOR UPDATE` without an index on `orders(status)` will hold connections. Add a partial index:

```sql
CREATE INDEX CONCURRENTLY idx_orders_status_pending ON orders(status) WHERE status='PENDING_PAYMENT';
```

## Query Optimization
- Add `statement_timeout` at the session level (5000ms default) and override per slow query.
- Use `EXPLAIN ANALYZE` to confirm index usage.
- Paginate large batches; never load >1k rows into heap at once.

## Deadlock Handling
Deadlock found when trying to get lock — caused by inconsistent lock ordering under concurrent transactions. Standardize lock ordering by the primary key (e.g. `order_id`) and reduce transaction scope. See issue #48 for the ordering fix.

## Alerting
Alert on p95 latency >3s and pool `active==max` for >2m.
