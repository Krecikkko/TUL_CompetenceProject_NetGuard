# Detection quality

> **Update 9 December 2026 ([PHASE3_REPORT.md](PHASE3_REPORT.md) §5):** rule-based Abnormal Connection Pattern added; Brute Force and Big Payload thresholds recalibrated on the calibration set. Evaluation set: rule-based all types F1 0.50 (FPR 0.118), statistical Abnormal F1 0.174. TC-011 still fails on its criterion "episodes found only by the statistical method"; both methods still raise alerts on normal traffic.

> **Update 8 December 2026 ([PHASE2_REPORT.md](PHASE2_REPORT.md)):** Rule-based vs statistical on the labelled fixtures re-measured (serviceIp 127.1.1.1 via NETGUARD_SERVICE_IP); PCAP scenarios compared both methods on the same captures. The synthetic Abnormal capture is no quality benchmark.

Measured on 4 December 2026, after the rollback of PR #14 and #15.

**The detectors find most anomalies, but they also raise alerts for normal traffic all the time.** In the evaluation data, every
normal block has at least one alert, from the rules and from the statistical method.

| | Anomalies found | False alarms (type × block) | F1 | F1 before the rollback |
|---|---|---|---|---|
| Rules | 11 of 16 | 38 of 144 | 0.338 | 0.344 |
| Statistical (z-score) | 12 of 16 | 104 of 144 | 0.182 | 0.193 |

The rollback made no relevant difference here. The analysis was restarted before each dataset, so the shared state ([#9](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/9)) could not
influence the result. The order of the flows is not fixed ([#11](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/11)), so the numbers can differ slightly in the next run.

Nearly all false alarms of the rules come from the brute-force rule: it counts normally closed connections as failed logins ([#27](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/27)). The port-scan
rule works without an error in this data.

The team has not set pass limits for these values (Test Plan 8.3), so TC-034 checks only that they were measured.

## How it was measured

- **Data:** 40 blocks of 120 s: 24 normal, 16 with one anomaly, 4 of each type. Synthetic, with known labels.
  See [TEST_DATA_MANIFEST.md](TEST_DATA_MANIFEST.md).
- **Unit:** one block and one anomaly type. A block counts as detected if the method raises at least one alert of that type
  in it, for the right address. Repeated alerts count once. This makes 160 decisions for each method.
- **"anomaly vs normal"** ignores the type: any alert in the block counts.
- **Settings:** the repository defaults. Nothing was tuned, and the detectors never see the labels.
- The data runs through the real importer, Kafka and analysis. `N/A` means a division by zero.

## Results: monitored service at 127.1.1.1

This is the only address the analysis is configured for.

| Method | Type | TP | FP | TN | FN | Precision | Recall | F1 | FPR | FNR |
|---|---|---|---|---|---|---|---|---|---|---|
| rule-based | PORT_SCAN | 4 | 0 | 36 | 0 | 1.0 | 1.0 | 1.0 | 0.0 | 0.0 |
| rule-based | DOS_LIKE | 2 | 1 | 35 | 2 | 0.667 | 0.5 | 0.571 | 0.028 | 0.5 |
| rule-based | BRUTE_FORCE_LIKE | 4 | 36 | 0 | 0 | 0.1 | 1.0 | 0.182 | 1.0 | 0.0 |
| rule-based | ABNORMAL_CONNECTION_PATTERN | 1 | 1 | 35 | 3 | 0.5 | 0.25 | 0.333 | 0.028 | 0.75 |
| rule-based | **all types** | 11 | 38 | 106 | 5 | 0.224 | 0.688 | 0.338 | 0.264 | 0.312 |
| rule-based | **anomaly vs normal** | 16 | 24 | 0 | 0 | 0.4 | 1.0 | 0.571 | 1.0 | 0.0 |
| statistical | PORT_SCAN | 4 | 4 | 32 | 0 | 0.5 | 1.0 | 0.667 | 0.111 | 0.0 |
| statistical | DOS_LIKE | 2 | 35 | 1 | 2 | 0.054 | 0.5 | 0.098 | 0.972 | 0.5 |
| statistical | BRUTE_FORCE_LIKE | 3 | 34 | 2 | 1 | 0.081 | 0.75 | 0.146 | 0.944 | 0.25 |
| statistical | ABNORMAL_CONNECTION_PATTERN | 3 | 31 | 5 | 1 | 0.088 | 0.75 | 0.158 | 0.861 | 0.25 |
| statistical | **all types** | 12 | 104 | 40 | 4 | 0.103 | 0.75 | 0.182 | 0.722 | 0.25 |
| statistical | **anomaly vs normal** | 16 | 24 | 0 | 0 | 0.4 | 1.0 | 0.571 | 1.0 | 0.0 |
| both | PORT_SCAN | 4 | 4 | 32 | 0 | 0.5 | 1.0 | 0.667 | 0.111 | 0.0 |
| both | DOS_LIKE | 3 | 35 | 1 | 1 | 0.079 | 0.75 | 0.143 | 0.972 | 0.25 |
| both | BRUTE_FORCE_LIKE | 4 | 36 | 0 | 0 | 0.1 | 1.0 | 0.182 | 1.0 | 0.0 |
| both | ABNORMAL_CONNECTION_PATTERN | 3 | 31 | 5 | 1 | 0.088 | 0.75 | 0.158 | 0.861 | 0.25 |
| both | **all types** | 14 | 106 | 38 | 2 | 0.117 | 0.875 | 0.206 | 0.736 | 0.125 |
| both | **anomaly vs normal** | 16 | 24 | 0 | 0 | 0.4 | 1.0 | 0.571 | 1.0 | 0.0 |

### Each anomaly

Number of alerts of the right type:

| Anomaly | Type | Rules | Statistical |
|---|---|---|---|
| medium attempts | BRUTE_FORCE_LIKE | 33 | 7 |
| fast attempts | BRUTE_FORCE_LIKE | 84 | 12 |
| fast scan | PORT_SCAN | 24 | 7 |
| medium scan | PORT_SCAN | 56 | 8 |
| 3 GB upload | ABNORMAL_CONNECTION_PATTERN | 212 | 15 |
| internal fan-out | ABNORMAL_CONNECTION_PATTERN | missed | 1 |
| SYN flood, one source | DOS_LIKE | missed | missed |
| held-open connections | DOS_LIKE | 16 | missed |
| 20x connection surge | ABNORMAL_CONNECTION_PATTERN | missed | 37 |
| HTTP flood, 200 sources | DOS_LIKE | missed | 344 |
| fast scan | PORT_SCAN | 17 | 5 |
| HTTP flood, one source | DOS_LIKE | 29 | 3 |
| 5x connection surge | ABNORMAL_CONNECTION_PATTERN | missed | missed |
| fast attempts | BRUTE_FORCE_LIKE | 74 | 14 |
| slow scan | PORT_SCAN | 11 | 7 |
| slow attempts | BRUTE_FORCE_LIKE | 2 | missed |

## Results: the same traffic with the service at 10.20.0.5

Here the rules raise port-scan and DoS alerts in every block without such an anomaly, and brute force is never found ([#26](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/26)).

| Method | Type | TP | FP | TN | FN | Precision | Recall | F1 | FPR | FNR |
|---|---|---|---|---|---|---|---|---|---|---|
| rule-based | PORT_SCAN | 4 | 36 | 0 | 0 | 0.1 | 1.0 | 0.182 | 1.0 | 0.0 |
| rule-based | DOS_LIKE | 3 | 36 | 0 | 1 | 0.077 | 0.75 | 0.14 | 1.0 | 0.25 |
| rule-based | BRUTE_FORCE_LIKE | 0 | 0 | 36 | 4 | N/A | 0.0 | N/A | 0.0 | 1.0 |
| rule-based | ABNORMAL_CONNECTION_PATTERN | 1 | 1 | 35 | 3 | 0.5 | 0.25 | 0.333 | 0.028 | 0.75 |
| rule-based | **all types** | 8 | 73 | 71 | 8 | 0.099 | 0.5 | 0.165 | 0.507 | 0.5 |
| rule-based | **anomaly vs normal** | 16 | 24 | 0 | 0 | 0.4 | 1.0 | 0.571 | 1.0 | 0.0 |
| statistical | PORT_SCAN | 3 | 36 | 0 | 1 | 0.077 | 0.75 | 0.14 | 1.0 | 0.25 |
| statistical | DOS_LIKE | 3 | 36 | 0 | 1 | 0.077 | 0.75 | 0.14 | 1.0 | 0.25 |
| statistical | BRUTE_FORCE_LIKE | 0 | 0 | 36 | 4 | N/A | 0.0 | N/A | 0.0 | 1.0 |
| statistical | ABNORMAL_CONNECTION_PATTERN | 4 | 32 | 4 | 0 | 0.111 | 1.0 | 0.2 | 0.889 | 0.0 |
| statistical | **all types** | 10 | 104 | 40 | 6 | 0.088 | 0.625 | 0.154 | 0.722 | 0.375 |
| statistical | **anomaly vs normal** | 16 | 24 | 0 | 0 | 0.4 | 1.0 | 0.571 | 1.0 | 0.0 |
| both | PORT_SCAN | 4 | 36 | 0 | 0 | 0.1 | 1.0 | 0.182 | 1.0 | 0.0 |
| both | DOS_LIKE | 3 | 36 | 0 | 1 | 0.077 | 0.75 | 0.14 | 1.0 | 0.25 |
| both | BRUTE_FORCE_LIKE | 0 | 0 | 36 | 4 | N/A | 0.0 | N/A | 0.0 | 1.0 |
| both | ABNORMAL_CONNECTION_PATTERN | 4 | 32 | 4 | 0 | 0.111 | 1.0 | 0.2 | 0.889 | 0.0 |
| both | **all types** | 11 | 104 | 40 | 5 | 0.096 | 0.688 | 0.168 | 0.722 | 0.312 |
| both | **anomaly vs normal** | 16 | 24 | 0 | 0 | 0.4 | 1.0 | 0.571 | 1.0 | 0.0 |

Raw data: [quality-results.json](../evidence/post-rollback-2026-12-04/quality-results.json). Before the rollback: [quality-results.json](../evidence/final-2026-12-03/quality-results.json).
