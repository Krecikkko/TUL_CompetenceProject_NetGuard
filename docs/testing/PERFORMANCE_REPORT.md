# Performance report

| Requirement | Verdict | Reason |
|---|---|---|
| NFR01: 5,000 flows/s for 5 minutes | **Not met** | Analysis and flow storage keep up. Storing the detections does not, and the importer reaches 2,758 flows/s. |
| NFR02: p95 at most 3 s | **Not met** | From Kafka to the detection it is 0.02 s. From the importer it takes minutes, because the importer reads the whole file first. |

The pass rule was set before the measurement: every stage must keep up for at least 300 s. Offered load is 5,100 flows/s, so the
result can be compared with 5,000 without a tolerance.

## 1. Steady load (TC-021, TC-022)

A generator publishes flows to Kafka in the importer's message format, because the importer cannot send at a steady rate. All
later stages are the real system. Each run started with an empty system, warmed up for 75 s and was then measured for 310 s. All
three runs are listed and all are valid: there were no pauses of the host.

Instances: 6 analysis, 6 flow consumers, 1 detection consumer.

| | Run 1 | Run 2 | Run 3 |
|---|---|---|---|
| Flows offered per second | 5,100 | 5,099 | 5,100 |
| Analysed per second | 5,100 | 5,099 | 5,101 |
| Stored per second | 5,098 | 5,104 | 5,100 |
| Detections created per second | 401 | 401 | 401 |
| **Detections stored per second** | **12.5** | **12.8** | **12.5** |
| Detections waiting at the end | 143,845 | 143,769 | 143,836 |
| Flows waiting at the end (analysis / storage) | 71 / 378 | 25 / 597 | 63 / 305 |
| Latency p50 | 0.011 s | 0.011 s | 0.011 s |
| Latency p95 | 0.02 s | 0.022 s | 0.021 s |
| Latency p99 | 0.03 s | 0.038 s | 0.033 s |
| Latency max | 0.07 s | 0.104 s | 0.076 s |
| Latency samples (missing) | 2480 (0) | 2480 (0) | 2480 (0) |
| Flows in the measured interval | 1,555,590 | 1,555,316 | 1,555,572 |
| Restarts / errors while sending | 0 / 0 | 0 / 0 | 0 / 0 |

Latency is the time from sending a flow to Kafka until the detection exists. Each probe is a port scan of 12 ports, so exactly
one known flow causes its detection.

**Why detections pile up:** for each detection the consumer searches the flow table, which has no suitable index ([#34](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/34)). With a
test-only index the rate rose from 23 to 378 per second. The load contains only 8 port scans per
second, so most of the 400 detections per second are false alarms ([#27](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/27)).

### Resources in run 1

| Service | CPU per instance, mean | CPU, highest | Memory, highest |
|---|---|---|---|
| analysis | 56 % | 68 % | 64 MiB |
| backend | 8 % | 72 % | 78 MiB |
| backend-detection-consumer | 11 % | 21 % | 77 MiB |
| backend-flow-consumer | 78 % | 88 % | 79 MiB |
| kafka | 326 % | 504 % | 1573 MiB |
| postgres | 285 % | 328 % | 406 MiB |

CPU is per instance; 100 % is one core.

## 2. Number of instances

Measured earlier on the same machine, also at 5,100 flows/s:

| Analysis / flow / detection instances | Result |
|---|---|
| 1 / 1 / 1 (default) | Analysis 3,000 flows/s, flow storage 2,600 flows/s, p95 139 s. One 17 s pause of the host. |
| 3 / 3 / 3 | Analysis 4,200, flow storage 4,600 flows/s |
| 3 / 6 / 1 | Flow storage keeps up, 38 scans not detected in time |
| **6 / 6 / 1** | **Analysis and flow storage keep up** |

These runs were for choosing the configuration and are not formal results. Set the number of instances in `.env`, see the
[README](../../README.md#scale-the-consumers). More instances help only if several datasets are imported, because all flows of one
dataset are on one partition ([#35](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/35)).

## 3. Import of one large file

The real importer reads 1.5 million flows (5 minutes of traffic at 5,000 flows/s) from one file.

| | Formal run | Earlier run |
|---|---|---|
| Flows / import time | 1,500,000 / 543.9 s | 1,500,000 / 564.1 s |
| **Importer throughput** | **2,758 flows/s** | **2,659 flows/s** |
| First flow in Kafka after | 57.9 s | 59.9 s |
| All flows analysed after | 547.2 s | 568.7 s |
| All flows stored after | 651.3 s | 1951.4 s |
| **p95 from import start to detection** | **517 s** | 537 s |
| Importer memory, highest | 1554 MiB | 1537 MiB |

The importer reads and sorts the complete file before it sends the first flow ([#36](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/36)). The requirement does not define
"data acceptance". This report uses the importer, because it is the only way to bring data into the system.

## Repeat the measurement

```bash
scripts/system-test/run-campaign.sh test-results/campaign performance capacity
```

Raw data, with a sample every 5 s: `performance-run1.json` to `performance-run3.json` and `importer-capacity.json` in
[the evidence folder](../evidence/final-2026-12-03/).
