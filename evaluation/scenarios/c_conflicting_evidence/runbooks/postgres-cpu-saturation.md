# Postgres CPU Saturation

## Symptoms
`postgres_cpu_utilization` above 90%, rising `slow_queries_per_min`, and application statement timeouts.

## Remediation
Identify the most expensive queries in `pg_stat_statements`, add indexes, and move analytical jobs to a replica.
