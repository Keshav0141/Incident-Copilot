# Application Connection Pool Exhaustion

## Symptoms
Requests wait for a database connection instead of executing. Typical log lines are `Connection is not available, request timed out` (HikariCP) with `active` equal to `total` and a growing `waiting` count. Latency rises sharply while throughput stays roughly flat, and callers may receive 503 responses.

## Diagnosis
1. Compare `hikaricp_connections_active` with `hikaricp_connections_max`. Exhaustion means active equals max while `hikaricp_connections_pending` grows.
2. Check database headroom: CPU, active backends versus `max_connections`, slow queries and lock waits. If the database has headroom, the bottleneck is the client pool size rather than the database.
3. Check recent deployments and configuration changes to pool settings.

## Remediation
- If a deployment reduced `maximumPoolSize`, roll back the change or restore the previous value.
- Keep the total pool size across all pods below the database `max_connections` limit.
- Alert when `hikaricp_connections_pending` stays above 10 for 5 minutes.
