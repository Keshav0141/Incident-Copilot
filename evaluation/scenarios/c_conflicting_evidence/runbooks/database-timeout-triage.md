# Database Timeout Triage

## Server-side or client-side
Application errors that mention a database timeout do not by themselves show that the database is overloaded. Compare them with database-side metrics for the same window: CPU, active connections versus `max_connections`, slow queries and lock waits.

- If database metrics show saturation, investigate queries, indexes and locks.
- If the database has headroom while clients time out, the failure is likely on the path between client and database: the connection pooler (PgBouncer), DNS, network (packet loss, retransmits, security groups) or client pool settings.

## Diagnostics
- Test connectivity from an affected pod: `pg_isready -h <host> -p 5432` and a timed TCP connect.
- Compare errors per pod and per node to find whether failures are localized.
- Inspect PgBouncer `SHOW POOLS` for `cl_waiting` if a pooler is in the path.
- Check node network metrics such as TCP retransmits and dropped packets.
