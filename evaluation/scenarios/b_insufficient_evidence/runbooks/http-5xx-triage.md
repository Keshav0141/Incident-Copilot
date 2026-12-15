# HTTP 5xx Triage

## Identify where the error is generated
A 502 from a load balancer means the proxy could not get a valid response from the upstream. Compare the load balancer status with the status the application logged for the same request ID. If the application logged a success or nothing at all, the failure is between the proxy and the application (connection reuse, keep-alive timeouts, pod termination, TLS) rather than in application code.

## Collect evidence
- Load balancer access logs with upstream connection errors and timing for the failing request IDs.
- Application logs filtered by the same request IDs.
- Pod lifecycle events (restarts, terminations, readiness changes) for the same time window.
- Keep-alive and idle timeout settings on both the proxy and the application server.

## Common causes
Idle keep-alive timeout on the application shorter than on the proxy, pods terminating without connection draining, and OOMKilled pods.
