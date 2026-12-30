# Benchmark evidence

## What the reports measure

These are historical local runs across several code versions. The table reads the aggregate row from each Locust HTML report at Git snapshot 4a77816. Users is the highest sampled user count in the history. RPS includes failed requests. Latencies are Locust percentiles in milliseconds. Mixed combines both traffic classes. Follow the report links for the original timestamps, durations, errors and charts.

| Report | Workload | Users | Requests | Failed | RPS | P50 | P95 | P99 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| [test_05cpu](../test_05cpu.html) | /health | 100 | 10,377 | 5,076 | 176.53 | 340 | 730 | 930 |
| [test_1cpu](../test_1cpu.html) | /health | 100 | 16,131 | 1,681 | 275.18 | 88 | 260 | 360 |
| [test_2cpu](../test_2cpu.html) | /health | 100 | 16,356 | 0 | 277.43 | 77 | 250 | 390 |
| [workers_2](../workers_2.html) | /health | 100 | 12,127 | 0 | 213.04 | 110 | 500 | 830 |
| [async_2_workers](../Proofs_docs/async_2_workers.html) | /{short_code} | 490 | 18,782 | 0 | 310.92 | 390 | 1100 | 1500 |
| [async_4_workers_500_users](../Proofs_docs/async_4_workers_500_users.html) | /{short_code} | 500 | 16,386 | 0 | 271.95 | 880 | 2000 | 15000 |
| [cache_stampede](../Proofs_docs/cache_stampede.html) | /{short_code} | 100 | 7,586 | 0 | 259.30 | 93 | 390 | 1800 |
| [HotKeyUser](../Proofs_docs/HotKeyUser.html) | Hot key | 100 | 3,335 | 47 | 57.21 | 200 | 8500 | 25000 |
| [mixed_nginx_updated](../Proofs_docs/mixed_nginx_updated.html) | Mixed | 100 | 10,757 | 11 | 182.01 | 130 | 1100 | 3300 |
| [MixedTrafficUser](../Proofs_docs/MixedTrafficUser.html) | Mixed | 100 | 11,931 | 1,238 | 201.65 | 120 | 680 | 2100 |
| [monitoring_hotkey](../Proofs_docs/monitoring_hotkey.html) | Hot key | 100 | 12,057 | 89 | 103.45 | 270 | 2300 | 9600 |
| [monitoring_mixed](../Proofs_docs/monitoring_mixed.html) | Mixed | 100 | 16,615 | 43 | 139.70 | 230 | 1600 | 5100 |
| [monitoring_random](../Proofs_docs/monitoring_random.html) | Uniform random | 100 | 11,124 | 15 | 94.25 | 440 | 2700 | 4100 |
| [nginx_2_instances](../Proofs_docs/nginx_2_instances.html) | /{short_code} | 100 | 16,090 | 0 | 271.68 | 77 | 230 | 350 |
| [RandomURLUser](../Proofs_docs/RandomURLUser.html) | Uniform random | 100 | 5,036 | 6 | 86.91 | 410 | 2700 | 4500 |
| [redirect_2_workers](../Proofs_docs/redirect_2_workers.html) | /{short_code} | 100 | 12,722 | 0 | 217.85 | 98 | 500 | 1100 |
| [redirect_4_workers](../Proofs_docs/redirect_4_workers.html) | /{short_code} | 100 | 16,037 | 0 | 272.43 | 89 | 290 | 430 |
| [redirect_8_workers](../Proofs_docs/redirect_8_workers.html) | /{short_code} | 100 | 15,099 | 34 | 258.85 | 82 | 390 | 680 |
| [redis_workers_8_cold](../Proofs_docs/redis_workers_8_cold.html) | /{short_code} | 100 | 15,108 | 30 | 258.56 | 95 | 290 | 490 |
| [redis_workers_8_warm](../Proofs_docs/redis_workers_8_warm.html) | /{short_code} | 100 | 15,955 | 0 | 272.10 | 91 | 290 | 380 |
| [workers_1](../Proofs_docs/workers_1.html) | /health | 100 | 9,538 | 0 | 161.30 | 230 | 580 | 2600 |
| [workers_4](../Proofs_docs/workers_4.html) | /health | 100 | 13,342 | 0 | 239.97 | 72 | 320 | 610 |
| [workers_8](../Proofs_docs/workers_8.html) | /health | 100 | 18,963 | 0 | 322.67 | 46 | 110 | 190 |
| [workers_8a](../Proofs_docs/workers_8a.html) | /{short_code} | 100 | 13,977 | 0 | 237.25 | 99 | 300 | 600 |

## What the comparisons support

### Workers and asynchronous I/O

At 100 sampled users, the 1/2/4/8 worker health reports show 161/213/240/323 RPS rounded. Health skips the redirect dependencies. In the synchronous redirect series at 5fa607f, four workers produced the highest observed throughput and lowest P95 of the three configurations. Eight workers added 34 failures. Worker counts come from report names. The reports do not capture a complete resource manifest.

Commit 2228d3f introduced async redirects. The two async reports peaked at 490 and 500 sampled users, versus 100 for the synchronous series. The 15 s P99 in the four-worker async run matters even with zero failures. These runs cannot isolate the effect of async I/O. Repeat with identical concurrency, cache state, hardware and dependency versions before claiming a speedup.

### Redis and cache stampedes

The eight-worker cold and warm reports show 258.56 and 272.10 RPS respectively, with the same 290 ms P95. A cold start can warm within a test. The [Redis PDF](../Proofs_docs/Reddis/1URL_Shortener_Redis_Benchmark1.pdf) records 9,324 cached requests with zero failures at 20 peak users and a screenshot-based baseline. Its 99.87% hit ratio uses cumulative counters. The two other [resource](../Proofs_docs/Reddis/2Api_Response__by__resource_Test.pdf) and [Locust](../Proofs_docs/Reddis/3Locust_Report_2026-12-27.pdf) PDFs describe the same 16,350-request health result at 272.32 RPS. Count it once.

Earlier Redis INFO deltas from the matching `*_redis_before.txt` and `*_redis_after.txt` in [Proofs_docs](../Proofs_docs/) were 3,198 hits / 60 misses for HotKeyUser, 1,031 / 3,999 for RandomURLUser and 8,731 / 1,992 for MixedTrafficUser. These server-wide lookups can include locks and repeat checks. They differ from the later redirect-only counters. The stampede run had zero HTTP failures. It lacks a matched unlocked run and a count of concurrent SQL reads for the expired key, so lock effectiveness remains unquantified.

### Nginx and failover

The two-instance report at 5427646 recorded 16,090 requests without failures. A later 12-request smoke check split 6/6 across the APIs. Neither establishes recovery time after stopping an instance. No controlled failover timeline was found. In the monitored hot-key run, Nginx reported 48 final 502 responses with two upstream statuses and 48 no-live-upstream errors. Passive retries cannot guarantee availability.

For a controlled local drill, send repeated GET requests through port 8003 while watching `X-Upstream` and status. Record timestamps before and after `docker compose stop api2`, restore it with `docker compose start api2` and record when both addresses return. Keep this separate from baseline runs.

### Monitoring and traffic distribution

The three monitoring reports from 30 December 2026 used 100 users for roughly two minutes. Mixed had the highest average RPS, random had the fewest failures and hot key had the worst P99. None was error-free. Prior two-minute Prometheus samples near each run's end showed approximately 96%, 40% and 87% initial cache hits for hot, random and mixed respectively. Rolling rates, Locust totals and peak graph values have different denominators.

During the hot run (10:31:21-10:33:18 UTC), the 89 failures split into 41 HTTP 500 and 48 HTTP 502. The [review](FINAL_REVIEW.md) separates confirmed causes from hypotheses. Earlier CSV and HTML scenarios predate the monitored stack and have different durations. Do not combine them into one average. Prometheus measured both API containers and three exporters during smoke testing. A successful scrape can hide a dead worker.

### Kafka recovery and analytics

Prior local recovery verified a malformed record at partition 0 offset 0. Only the analytics-group position for that partition advanced to 1. After restarting, 10 pending valid clicks were saved, including seven from a 15-click test. Committed offsets reached 11, 3 and 10, with zero lag on all three partitions. The restart integration test checks replay and duplicate safety on an isolated topic. Neither observation guarantees that all HTTP clicks reached Kafka. Queue overflow occurs before the broker can measure lag.

The [SQL benchmark](../scripts/benchmark_click_index.sql) used one million synthetic events in a temporary table. The [learning log](LEARNING_LOG.md) records a median of 149.560 ms before and 10.128 ms after adding the composite index for a seven-day count, with 7,792 matches and zero heap fetches after vacuum. The original 23-row table used a sequential scan after migration. This result applies to one count query, not the full endpoint.

## Reproduction limits

The historical log and Prometheus observations above came from the local investigation. Raw service logs and the Prometheus volume are outside Git. This review parsed the saved reports and reran functional tests. It did not repeat load experiments.

Use the [README](../README.md) commands. Record the Git revision, actual container limits, worker counts, host load, Locust CPU warnings, ramp, cache state, queue depth and lag. Start each run from a documented cache state, let queues drain, use separate time windows and rotate scenario order. Repeat each configuration and report successful RPS, errors and tail latency together. Shared Docker Desktop resources, cache carryover, restarts, different wait times across revisions and load generator saturation can all affect comparisons.

