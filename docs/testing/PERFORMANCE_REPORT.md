# Performance report

> **Update 9 December 2026 ([PHASE3_REPORT.md](PHASE3_REPORT.md) §6):** NFR01 PASS: about 5,800 flows/s analysed and stored over 300 s (four real importers, bigFlows.pcap). NFR02 PASS with two analysis instances (p95 2.22 s at 5,884 flows/s); with one instance p95 3.47 s. One run per configuration, on a laptop.

> **Update 8 December 2026 ([PHASE2_REPORT.md](PHASE2_REPORT.md)):** NFR01 FAIL: with bigFlows.pcap through four real importers the analysis sustained 2,444 flows/s over 300 s (publication 4,348, storage 4,264). NFR02 NOT VERIFIED: 5,000 flows/s could not be offered; the processing delay reached p95 132.6 s at 4,348 flows/s. The synthetic Kafka load below is no longer used for NFR01/NFR02.

Measured on 4 December 2026, after the rollback of PR #14 and #15 (`main` at `7a27ce5`).

| Requirement | Verdict | Reason |
|---|---|---|
| NFR01: 5,000 flows/s for 5 minutes | **Not met** | No stage behind Kafka keeps up, and the importer reaches 1,808 flows/s |
| NFR02: p95 at most 3 s | **Not met** | At 5,000 flows/s no detection is created within 3 s |

The pass rule was set before the measurement: every stage must keep up for at least 300 s. Offered load is 5,100 flows/s, so the
result can be compared with 5,000 without a tolerance.

## 1. Steady load (TC-021, TC-022)

A generator publishes flows to Kafka in the importer's message format, because the importer cannot send at a steady rate. All
later stages are the real system. **This measures the system from Kafka onwards, not the importer** (see section 2). The run
started with an empty system, warmed up for 75 s and was then measured for 305 s.

Instances: 1 analysis, 6 flow consumers, 1 detection consumer. Several analysis instances are not supported, see section 3.

| | Formal run | Same test on battery | Before the rollback (first of 3 runs) |
|---|---|---|---|
| Analysis instances | 1 | 1 | 6 |
| Flows offered per second | 5,101 | 5,099 | 5,100 |
| **Analysed per second** | **2,248** | 1,175 | 5,100 |
| **Stored per second** | **4,082** | 3,260 | 5,098 |
| Detections created per second | 1,183 | 627 | 401 |
| **Detections stored per second** | **19** | 13 | 12.5 |
| Flows waiting at the end (analysis / storage) | 1,050,732 / 385,335 | 1,486,148 / 703,788 | 71 / 378 |
| Detections waiting at the end | 508,462 | 276,179 | 143,845 |
| Highest memory: analysis / Kafka | 484 / 1,417 MiB | 392 / 1,268 MiB | 64 / 1,573 MiB |
| CPU, mean: analysis / one flow consumer / PostgreSQL | 116 / 73 / 296 % | 108 / 85 / 295 % | 56 / 78 / 285 % |
| Restarts / errors while sending | 0 / 0 | 0 / 0 | 0 / 0 |

100 % CPU is one core. The laptop ran on battery during the first run, and the power supply was connected for the formal one.

**Repetitions:** the Test Plan proposes three. The first two valid runs both fail by a large margin, so the third was left out. One more run was
invalid, because Windows suspended the machine for 20 minutes.

### Latency at 5,000 flows/s

| From → to | p50 | p95 | p99 | Samples | Missing |
|---|---|---|---|---|---|
| Sending a flow → accepted by Kafka | 0.012 s | 0.013 s | 0.026 s | 19,634 | 0 |
| Sending a flow → detection created | 38 s | 149 s | 222 s | 1,575 | **905 of 2,480** |

Each probe is a port scan of 12 ports, so exactly one known flow causes its detection. "Missing" probes had no detection 60 s after
the load ended. They would raise the percentiles further, so the real p95 is higher than 149 s. No probe was answered within 3 s.

### What limits each stage

- **Detection storage (19/s):** for each detection the consumer searches the flow table, which has no suitable index ([#34](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/34)).
- **Analysis (2,248/s):** one Python process ([#35](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/35)).
- **Flow storage (4,082/s with 6 instances):** flows are distributed by source address. All responses of the monitored server have the same
  one, so **one of the six partitions receives 58 % of all flows** and only one consumer can read it. The other five have no backlog ([#35](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/35)).

## 2. Import of one large file

The real importer reads 1.5 million flows (5 minutes of traffic at 5,000 flows/s) from one file. Workload and definitions are the same as
before the rollback.

| | Now | Before the rollback |
|---|---|---|
| **Importer throughput** | **1,808 flows/s** | 2,758 flows/s |
| Import time | 829.8 s | 543.9 s |
| **First flow in Kafka after** | **2.5 s** | 57.9 s |
| **Importer memory, highest** | **67 MiB** | 1,554 MiB |
| All flows analysed after | 833 s | 547 s |
| All flows stored after | 833 s | 651 s |
| p95 from import start to detection | 783 s | 517 s |
| p95 from publication to detection | 0.022 s | not measured |
| Detections created / still waiting to be stored | 917,198 / 891,884 | 853,354 / not recorded |

The importer publishes while it reads, so the first flow arrives early and little memory is needed. It is still too slow for NFR01 ([#36](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/36)).
Analysis and flow storage had no backlog when the import ended, so the importer itself was the limit here. It uses one CPU core fully.

**The lower throughput cannot be attributed to the rollback.** The number of analysis instances changed too (6 → 1), and the power state of the
laptop, which changes results by a factor of two, was not recorded before.

### What "data acceptance" means

NFR02 does not define it. Three readings are possible, and the team has to choose one:

| Acceptance is … | p95 until the detection |
|---|---|
| the start of the import | 783 s. This is mostly the length of the import, not a delay of single flows. |
| the publication of the flow by the importer | 0.022 s, but only at 1,808 flows/s |
| the arrival of the flow in Kafka, at 5,000 flows/s | over 149 s |

None of them meets the requirement at 5,000 flows/s.

## 3. Number of instances

| Stage | Supported | Reason |
|---|---|---|
| Analysis | **1** | Flows of one dataset are spread over all partitions. Each of several instances would see only a part of the traffic, and totals, statistics and alerts would be wrong. The earlier recommendation of 6 instances is withdrawn. |
| Flow consumer | up to 6 | Storing a flow does not depend on other flows |
| Detection consumer | 1 | Only one instance was tested |
| Importer | several | Tested with two (TC-023). Their detections influence each other ([#9](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/9)). |

A restart or crash of the analysis clears its time windows. Kafka keeps the order only within a partition ([#11](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/11)).

## Repeat the measurement

```bash
scripts/system-test/run-campaign.sh test-results/campaign performance capacity
```

Connect the power supply and prevent standby. The scripts mark a run as invalid if the machine was suspended.

Raw data: [the evidence folder](../evidence/post-rollback-2026-12-04/). Before the rollback: [final-2026-12-03](../evidence/final-2026-12-03/).

---

## Targeted importer optimization verification — 2026-12-05

Branch `test/importer-optimization-verification` (candidate commit `597a411`).
Full verification report: [IMPORTER_OPTIMIZATION_REPORT.md](IMPORTER_OPTIMIZATION_REPORT.md).
Evidence: [docs/evidence/importer-optimization-2026-12-05/](../evidence/importer-optimization-2026-12-05/).

### Import of one large file — updated

Same workload (1.5 million flows, DS-07 JSONL), same host and harness. This is a targeted importer verification, not a new full-system
campaign: the historical column comes from the 2026-12-04 campaign above, and the system-level results in sections 1–2 still stand.
Throughput counts flows acknowledged by the broker: the importer's duration includes the final Kafka flush. Peak memory covers the
whole importer container, workers included, but is sampled every 1–2 s. Run 1 has no raw output file because run 2 overwrote it; run 2 is in
[capacity-run2.json](../evidence/importer-optimization-2026-12-05/capacity-run2.json).

| Metric | Historical baseline (2026-12-04) | Candidate run 1 | Candidate run 2 |
|---|---:|---:|---:|
| **Importer throughput (flows/s)** | **1,808** | **48,292** | **41,968** |
| Import time (s) | 829.8 | 31.1 | 35.7 |
| First flow in Kafka after (s) | 2.5 | 4.3 | 4.3 |
| Importer peak memory (MiB) | 67 | 346 | 335 |
| All 1,500,000 flows delivered | yes | yes | yes |
| Valid run | yes | yes | yes |

**NFR01 importer component target (≥5,000 flows/s): SATISFIED** (run 1: 48,292; run 2: 41,968).  
**NFR01 system-level target: NOT satisfied** — end-to-end throughput remains ~3,300 flows/s due to Analysis and Backend bottlenecks. This verification makes no NFR01 or NFR02 compliance claim.
