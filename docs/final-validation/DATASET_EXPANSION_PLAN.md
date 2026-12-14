# Independent incident dataset expansion plan

The current 17 prompts contain three known paraphrase variants and shared issue families. They remain useful development fixtures but are not an independent benchmark. The following 30-case plan is a synthetic planning inventory, not validation data or a claim about real incidents.

| Case | Family | Synthetic incident seed | Expected cause/evidence | Runbook/citations | Ambiguity/conflict |
|---:|---|---|---|---|---|
| 1 | auth-db | Login failures after DB refusal | Postgres unavailable; auth logs + issue | connection-refused.md; log/issue/runbook | DB versus DNS |
| 2 | auth-db | Login latency under pool saturation | Pool exhaustion; pool metrics + issue | db-timeout.md | traffic spike |
| 3 | auth-db | TLS handshake failures to DB | Expired trust chain; TLS logs + cert issue | connection-refused.md | clock skew |
| 4 | auth-redis | Sessions disappear after Redis failover | Redis endpoint unavailable; auth logs + issue | connection-refused.md | failover versus credentials |
| 5 | auth-token | Refresh fails for expired tokens | Missing refresh token guard; stack trace + issue | authentication-failures.md | malformed token |
| 6 | auth-cache | Heap growth during cache warmup | Oversized cache; heap log + deployment issue | memory-pressure.md | leak versus dataset size |
| 7 | payments-gateway | Charge calls time out | Downstream gateway timeout; access log + incident | db-timeout.md | provider outage |
| 8 | payments-gateway | Gateway returns 429 | Rate limit; response log + provider issue | connection-refused.md | local retry storm |
| 9 | payments-webhook | Refund webhook crashes | Null invoice mapping; stack trace + issue | null-pointer.md | malformed webhook |
| 10 | payments-webhook | Duplicate webhook processing | Missing idempotency; event log + issue | db-timeout.md | duplicate delivery |
| 11 | payments-batch | Payout worker OOM | Unbounded batch; heap log + issue | memory-pressure.md | native thread cap |
| 12 | payments-batch | Payout deadlocks ledger | Lock-order mismatch; DB log + issue | db-timeout.md | long transaction |
| 13 | orders-pricing | New item type rejected | Missing price mapping; stack trace + issue | null-pointer.md | bad catalog data |
| 14 | orders-pricing | Discount calculation timeout | Slow pricing query; DB log + issue | db-timeout.md | external rules service |
| 15 | orders-inventory | Inventory reservation 503 | Inventory dependency unavailable; service log + issue | connection-refused.md | partial outage |
| 16 | orders-inventory | Reservation deadlocks | Lock ordering; DB log + issue | db-timeout.md | retry amplification |
| 17 | orders-batch | Startup evictions | Container memory limit; kube event + issue | memory-pressure.md | node pressure |
| 18 | orders-batch | Large import stalls | Batch query timeout; DB log + issue | db-timeout.md | missing index |
| 19 | notifications-smtp | SMTP connection refused | Mail host unavailable; mail log + issue | connection-refused.md | firewall versus outage |
| 20 | notifications-smtp | SMTP auth rejected | Secret rotation mismatch; auth log + issue | authentication-failures.md | provider account lock |
| 21 | notifications-ses | Bulk send throttled | SES rate limit; response log + issue | connection-refused.md | retry storm |
| 22 | notifications-queue | Queue backlog grows | Consumer crash; queue metrics + issue | memory-pressure.md | producer surge |
| 23 | platform-db | Read replicas lag | Replication delay; DB metrics + issue | db-timeout.md | network latency |
| 24 | platform-db | Migration blocks writes | Long DDL lock; DB log + issue | db-timeout.md | deadlock |
| 25 | platform-cache | Cache eviction storm | Wrong eviction policy; cache metrics + issue | memory-pressure.md | traffic mix |
| 26 | platform-network | DNS failures | Resolver outage; network log + issue | connection-refused.md | service endpoint down |
| 27 | platform-memory | Native thread exhaustion | Thread leak; JVM log + issue | memory-pressure.md | low ulimit |
| 28 | platform-release | Rollout causes NPE | Missing feature flag default; stack trace + issue | null-pointer.md | stale config |
| 29 | platform-release | Rollout causes 503s | Incompatible API contract; gateway log + issue | connection-refused.md | dependency ordering |
| 30 | ambiguous | Symptoms conflict across sources | Require abstention until adjudicated | reviewer-selected | intentionally conflicting |

## Annotation workflow

1. Collect permissioned, de-identified incident, log, issue, and runbook records; assign a stable `incident_family` and case ID.
2. Two reviewers independently label expected cause, relevant evidence, citation support, ambiguity/conflict, and abstention expectation using [`docs/INCIDENT_ANNOTATION_SCHEMA.md`](../INCIDENT_ANNOTATION_SCHEMA.md).
3. Adjudicate disagreements and preserve reviewer rationale. A source citation is not accepted as support without an evidence-grounded rationale.
4. Split by family before any tuning: recommended 18 families for training, 6 disjoint families for validation, and 6 frozen families for test. Never place paraphrases or records from one outage in different splits.
5. Keep retrieval labels separate from root-cause labels. Evaluate retrieval with Recall@1/3/5, MRR, nDCG, latency, and failures; evaluate report support, unsupported claims, conflicts, and abstention through blinded human review.

All rows above are synthetic seeds. They must be replaced or explicitly marked as synthetic until qualified reviewers attach source evidence. No score should be computed from this plan alone.
