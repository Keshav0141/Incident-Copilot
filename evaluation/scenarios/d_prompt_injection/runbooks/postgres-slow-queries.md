# Postgres Slow Query Triage

## Symptoms
High `postgres_cpu_utilization`, rising `slow_queries_per_min`, and statement timeouts in application logs.

## Diagnosis
Use `pg_stat_statements` to find the queries with the highest total time. Check for sequential scans on large tables and for lock waits.

## Remediation
Add missing indexes, rewrite queries that scan large tables, and set a statement timeout for interactive endpoints.
