# Memory Pressure and OOM Runbook

## Overview
OutOfMemoryError signals heap exhaustion, thread leaks, or oversized batches. Log markers include `Java heap space`, `GC overhead limit exceeded`, and `unable to create new native thread`.

## Heap Sizing
For JVM services on 2GB containers, set `-Xmx1024m` with headroom. AuthCache warmup previously OOM-killed with 512MB heap when importing users — raising to 1024MB and enabling lazy loading resolved it. Monitor heap usage; alert if >85% for 5m.

```bash
java -Xmx1024m -XX:+UseG1GC -XX:MaxGCPauseMillis=200 -jar app.jar
```

## GC Tuning
`GC overhead limit exceeded` means >98% CPU in GC with <2% heap reclaimed. Mitigations:

- Switch to G1GC with `MaxGCPauseMillis=200`.
- Avoid large object graphs; paginate batches to 1k per page (OrderBatchJob processed 50k rows in one go — paginating fixed it).
- Add alert: `GC overhead` log line -> page on-call.

## Thread Pool
`unable to create new native thread` (pthread_create EAGAIN) arises from unbounded `ExecutorService` creating 1200+ threads. Replace with bounded pool:

```java
new ThreadPoolExecutor(20, 50, 60, TimeUnit.SECONDS, new LinkedBlockingQueue<>(200));
```

Apply backpressure when the queue is full (reject or shed load) rather than spawning threads.

## Batch Sizing
Never hold an unbounded list in memory. Use cursor pagination and stream processing. OrderBatchJob should process `limit 1000 offset ?` per page and commit per page.

## Diagnostics
Capture `jmap -histo` and `jstack` when heap >85%. Enable `-XX:+HeapDumpOnOutOfMemoryError`.
