# Known limitations

Updated on 8 December 2026 for Stage 3 (base `46dbbec` plus the uncommitted Stage 2 and Stage 3 changes; evidence in
[PHASE3_REPORT.md](PHASE3_REPORT.md)). Each entry says how to reproduce it or where the evidence is. Items resolved in
Stage 3 are listed at the end, so the history stays traceable.

## Detection

| Limitation | Evidence | Issue |
|---|---|---|
| The analysis knows **one monitored service** (`NETGUARD_SERVICE_IP`). Brute Force and DoS rules, and the attribution of detections, are relative to it. Changing it needs a restart of the analysis. | README "Analysis configuration" | [#26](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/26) |
| **Statistical false positives:** the z-score method (z > 3 at window close) raises a few alerts on benign traffic, e.g. 6 on the synthetic normal capture and some on baseline hosts of the abnormal capture. Statistical alerts are reported as observations, not as attacks. | `scenario.py normal`, quality stage | [#27](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/27) |
| The **real captures raise additional detections** besides the expected anomaly. For example, the Slowloris capture also raises rule-based Abnormal Connection Pattern alerts during its connection surge. They are listed as observations. | scenario JSON files in `test-results/phase3` | – |
| The **Brute HTTPS capture is not detected** as Brute Force. Its failed logins are at most 3/4/15 per 1/10/60 s against thresholds of > 12/25/60. The capture and its timestamps were not changed, and it is now supplementary. Brute Force is demonstrated with the synthetic laboratory capture `brute-force-lab.pcap`. | `scenario.py brute-https` | – |
| The Brute Force rule counts short connections (≤ 5 s) that the service closes. A login service that keeps failed connections open longer is not covered. | WindowFeatureTests | – |
| SYN floods towards a non-service address and distributed floods (many sources) are not detected by the rules. | TC-008 notes | [#28](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/28) |
| The labelled quality fixtures are synthetic. The real captures have no per-flow labels, so precision and recall on real traffic are not measured. The team has set no minimum quality figures. | [DETECTION_QUALITY_REPORT.md](DETECTION_QUALITY_REPORT.md) | – |

## Processing semantics

| Limitation | Evidence | Issue |
|---|---|---|
| The analysis keeps its state **in memory, per dataset id**. A restart (crash, deployment, configuration change) loses the open windows and the statistical baselines. Processing resumes from the committed Kafka offsets, and detections of the reprocessed batch carry the same deterministic id, so the backend stores them once. | `scenario.py resilience` | – |
| **No allowed lateness:** a flow that arrives after its window has closed is counted in the window open at that time. A port scan whose second half arrives 30 s late is therefore not detected (TC-025 "delayed events" fails). Detections whose triggering flow is late carry the Kafka header `netguard-trigger-late: 1`. Reordering inside one window gives the same result. **With several concurrent importers** of one dataset, the faster importer can reach the end of the capture first; the slower importer's flows are then counted in the last open window, although they ended before it. A detection there is an artifact of arrival order: its window lists no flow of the detected host pair (measured on 9 December 2026: 2 to 5 of the 13 to 17 DOS_LIKE detections of each multi-importer run, 0 in single-import runs; the scenario check, which inspects one detection, failed in 1 of 4 runs. The attack is still detected in windows that do contain its flows). | TC-025, scenario multi-importer | [#32](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/32) |
| Long flows are emitted by the importer when they end, so they reach the analysis after flows that started later. The analysis counts them in the window open at arrival. The API therefore lists a window's flows by overlap (flows active in the window), up to the importer's 30 min active timeout. | scenario traceability checks, `test_window_flows_include_long_flows_active_in_the_window` | – |
| A re-import under the **same dataset id** is recognised as a replay only if it starts more than 60 s (the longest window) before the dataset's newest event. Then it starts from a fresh state and gives the same detections, which the backend stores once (same detection ids). A replay of a capture shorter than 60 s continues the old state. | ReplayTests, TC-025 | [#12](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/12) |
| Several imports into **one dataset id in parallel** interleave on one analysis state. One importer can be seconds behind the other in event time, so some of its flows are late (see above), and the extra (non-expected) detections can differ from a single import. | `scenario.py multi-importer` | [#11](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/11) |
| Several analysis instances share the datasets by partition (each import is processed by one instance). This was tested in the performance benchmark only (2 instances). A rebalance during an import moves the dataset with its state lost, as after a restart. | PHASE3_REPORT §6 | [#35](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/35) |
| A flow is counted in the window of its start time (F05 convention in `Config.py`), not spread over the windows it lasts. | `Config.py` | – |
| **TC-011:** both methods detect the same Abnormal Connection Pattern episodes of the labelled evaluation set, so the criterion "episodes found only by the statistical method" fails. The statistical method runs separately (z-score at window close) and detects by itself in the `statistical` scenario. The per-host statistical checks are off by default (`NETGUARD_PER_HOST_STATISTICAL`). | quality stage | – |

## Platform and environment

| Limitation | Evidence |
|---|---|
| Kafka and PostgreSQL run as **single instances** (no broker or database high availability). A short database outage is bridged: consumers retry and store afterwards (TC-031). | TC-031 |
| Kafka has **no authentication or encryption**. It is reachable on the isolated network and on `127.0.0.1` only. The API requires a session login. | SECURITY_REPORT.md |
| Performance was measured on **one laptop** (WSL2, 22 threads), with the load generator on the same machine, one run per configuration. NFR02 (p95 ≤ 3 s) is met with **two analysis instances** (p95 2.22 s). With the default single instance, p95 is 3.47 s under the bursty load of four unpaced importers. | [PHASE3_REPORT.md](PHASE3_REPORT.md) §6 |
| Configuration changes (thresholds, serviceIp) take effect only after the analysis is restarted. Every configuration in effect is stored (`GET /api/config/`). | README |
| The PCAP captures are not in Git, so the PCAP scenarios run locally only, not in GitHub Actions. | [TEST_DATA_MANIFEST.md](TEST_DATA_MANIFEST.md) |
| F14 (traffic simulator) is **withdrawn**. TC-019 still fails, and is not counted. | TC-019 |

## Resolved in Stage 3 (8 December 2026)

| Former limitation | Resolution | Issue |
|---|---|---|
| Unique destination addresses and the new-connection rate were not calculated | computed per window in the analysis (evidence features) and in `/api/windows/<id>/statistics/` (TC-004 passes) | [#22](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/22) |
| The detection configuration was not stored | published at start to `analysis.config`, stored, `GET /api/config/` | [#23](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/23) |
| A detection could not be traced to its import | dataset id, ingestion id and triggering flow id stored with flows and detections; `GET /api/detections/<id>/flows/` | [#24](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/24), [#25](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/25) |
| No pagination: `/api/flows/` returned the whole table | `limit`/`offset` (default 500, max 5,000), flow filters, `/api/statistics/` | [#21](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/21) |
| Kafka messages were not validated; invalid ones were stored or blocked consumers | validated against the v1 contract in the analysis and both backend consumers; logged with topic/partition/offset and skipped (TC-037 passes) | [#31](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/31) |
| Rule-based Abnormal Connection Pattern never ran (`shouldSendPatternAlerts` never True) | enabled after the first closed window (warm-up), compares flows per window with the baseline (`scenario.py abnormal` passes) | – |
| All imports shared one analysis state | state per dataset id (known-defects suite passes) | [#9](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/9) |
| Windows rolled over after the detection (TC-006) | rollover before counting, inclusive end, documented convention (TC-006 passes) | [#17](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/17) |
| Brute Force alerts on ordinary browser connections (Slowloris) | 1 s threshold above browser parallelism, only short service-closed connections counted (0 Brute Force on Slowloris) | [#27](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/27) |
| The Brute Force deduplication compared an enum name with an enum | explicit deduplication key | – |
| Duplicates of a flow or a detection were stored twice | unique (ingestion id, flow id); detection id deduplicated | [#32](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/32) |
| The analysis did not log datasets or detections (TC-031) | logs dataset, detections, statistics every 10 s; consumers log dataset/ingestion | – |
| The analysis sustained only about 2,400 flows/s (NFR01 failed) | batches of 2,000 (`NETGUARD_ANALYSIS_BATCH`) instead of 10 with a synchronous commit, and evidence features computed only for published alerts. More than 5,800 flows/s over 300 s; NFR01 passes | [#35](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/35) |
| `flowQueues` grew with every flow | no longer filled; idle datasets are evicted after `NETGUARD_DATASET_IDLE_SECONDS` | – |
