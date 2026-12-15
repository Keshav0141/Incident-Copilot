# OOMKilled Pods

## Symptoms
Pods restart with reason `OOMKilled`, `pod_restarts` rises, and memory utilization approaches the container limit before each restart.

## Remediation
Raise the memory limit, fix unbounded caches or batches, and add readiness probes so traffic is not sent to pods that are starting.
