# SMTP Delivery Failures

## Symptoms
Relays return 4xx temporary failures such as `421 4.7.0`. Messages are queued for retry.

## Remediation
Fail over to the secondary relay if the error rate stays above 5% for 15 minutes. Temporary failures do not affect request latency of other services.
