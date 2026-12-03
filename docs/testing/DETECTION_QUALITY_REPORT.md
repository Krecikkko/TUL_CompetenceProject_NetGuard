# Detection quality

**The detectors find most anomalies, but they also raise alerts for normal traffic all the time.** In the evaluation data, every
normal block has at least one alert, from the rules and from the statistical method.

| | Anomalies found | False alarms (type × block) | F1 |
|---|---|---|---|
| Rules | 11 of 16 | 37 of 144 | 0.344 |
| Statistical (z-score) | 13 of 16 | 106 of 144 | 0.193 |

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
| rule-based | ABNORMAL_CONNECTION_PATTERN | 1 | 0 | 36 | 3 | 1.0 | 0.25 | 0.4 | 0.0 | 0.75 |
| rule-based | **all types** | 11 | 37 | 107 | 5 | 0.229 | 0.688 | 0.344 | 0.257 | 0.312 |
| rule-based | **anomaly vs normal** | 16 | 24 | 0 | 0 | 0.4 | 1.0 | 0.571 | 1.0 | 0.0 |
| statistical | PORT_SCAN | 4 | 4 | 32 | 0 | 0.5 | 1.0 | 0.667 | 0.111 | 0.0 |
| statistical | DOS_LIKE | 2 | 33 | 3 | 2 | 0.057 | 0.5 | 0.103 | 0.917 | 0.5 |
| statistical | BRUTE_FORCE_LIKE | 3 | 35 | 1 | 1 | 0.079 | 0.75 | 0.143 | 0.972 | 0.25 |
| statistical | ABNORMAL_CONNECTION_PATTERN | 4 | 34 | 2 | 0 | 0.105 | 1.0 | 0.19 | 0.944 | 0.0 |
| statistical | **all types** | 13 | 106 | 38 | 3 | 0.109 | 0.812 | 0.193 | 0.736 | 0.188 |
| statistical | **anomaly vs normal** | 16 | 24 | 0 | 0 | 0.4 | 1.0 | 0.571 | 1.0 | 0.0 |
| both | PORT_SCAN | 4 | 4 | 32 | 0 | 0.5 | 1.0 | 0.667 | 0.111 | 0.0 |
| both | DOS_LIKE | 3 | 33 | 3 | 1 | 0.083 | 0.75 | 0.15 | 0.917 | 0.25 |
| both | BRUTE_FORCE_LIKE | 4 | 36 | 0 | 0 | 0.1 | 1.0 | 0.182 | 1.0 | 0.0 |
| both | ABNORMAL_CONNECTION_PATTERN | 4 | 34 | 2 | 0 | 0.105 | 1.0 | 0.19 | 0.944 | 0.0 |
| both | **all types** | 15 | 107 | 37 | 1 | 0.123 | 0.938 | 0.217 | 0.743 | 0.062 |
| both | **anomaly vs normal** | 16 | 24 | 0 | 0 | 0.4 | 1.0 | 0.571 | 1.0 | 0.0 |

### Each anomaly

Number of alerts of the right type:

| Anomaly | Type | Rules | Statistical |
|---|---|---|---|
| medium attempts | BRUTE_FORCE_LIKE | 16 | 9 |
| fast attempts | BRUTE_FORCE_LIKE | 79 | 14 |
| fast scan | PORT_SCAN | 27 | 7 |
| medium scan | PORT_SCAN | 48 | 14 |
| 3 GB upload | ABNORMAL_CONNECTION_PATTERN | 293 | 7 |
| internal fan-out | ABNORMAL_CONNECTION_PATTERN | missed | 3 |
| SYN flood, one source | DOS_LIKE | missed | missed |
| held-open connections | DOS_LIKE | 9 | missed |
| 20x connection surge | ABNORMAL_CONNECTION_PATTERN | missed | 39 |
| HTTP flood, 200 sources | DOS_LIKE | missed | 110 |
| fast scan | PORT_SCAN | 16 | 4 |
| HTTP flood, one source | DOS_LIKE | 18 | 4 |
| 5x connection surge | ABNORMAL_CONNECTION_PATTERN | missed | 3 |
| fast attempts | BRUTE_FORCE_LIKE | 78 | 20 |
| slow scan | PORT_SCAN | 11 | 11 |
| slow attempts | BRUTE_FORCE_LIKE | 2 | missed |

## Results: the same traffic with the service at 10.20.0.5

Here the rules raise port-scan and DoS alerts in every block without such an anomaly, and brute force is never found ([#26](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/26)).

| Method | Type | TP | FP | TN | FN | Precision | Recall | F1 | FPR | FNR |
|---|---|---|---|---|---|---|---|---|---|---|
| rule-based | PORT_SCAN | 4 | 36 | 0 | 0 | 0.1 | 1.0 | 0.182 | 1.0 | 0.0 |
| rule-based | DOS_LIKE | 3 | 36 | 0 | 1 | 0.077 | 0.75 | 0.14 | 1.0 | 0.25 |
| rule-based | BRUTE_FORCE_LIKE | 0 | 0 | 36 | 4 | N/A | 0.0 | N/A | 0.0 | 1.0 |
| rule-based | ABNORMAL_CONNECTION_PATTERN | 1 | 0 | 36 | 3 | 1.0 | 0.25 | 0.4 | 0.0 | 0.75 |
| rule-based | **all types** | 8 | 72 | 72 | 8 | 0.1 | 0.5 | 0.167 | 0.5 | 0.5 |
| rule-based | **anomaly vs normal** | 16 | 24 | 0 | 0 | 0.4 | 1.0 | 0.571 | 1.0 | 0.0 |
| statistical | PORT_SCAN | 4 | 36 | 0 | 0 | 0.1 | 1.0 | 0.182 | 1.0 | 0.0 |
| statistical | DOS_LIKE | 3 | 36 | 0 | 1 | 0.077 | 0.75 | 0.14 | 1.0 | 0.25 |
| statistical | BRUTE_FORCE_LIKE | 0 | 0 | 36 | 4 | N/A | 0.0 | N/A | 0.0 | 1.0 |
| statistical | ABNORMAL_CONNECTION_PATTERN | 4 | 34 | 2 | 0 | 0.105 | 1.0 | 0.19 | 0.944 | 0.0 |
| statistical | **all types** | 11 | 106 | 38 | 5 | 0.094 | 0.688 | 0.165 | 0.736 | 0.312 |
| statistical | **anomaly vs normal** | 16 | 24 | 0 | 0 | 0.4 | 1.0 | 0.571 | 1.0 | 0.0 |
| both | PORT_SCAN | 4 | 36 | 0 | 0 | 0.1 | 1.0 | 0.182 | 1.0 | 0.0 |
| both | DOS_LIKE | 3 | 36 | 0 | 1 | 0.077 | 0.75 | 0.14 | 1.0 | 0.25 |
| both | BRUTE_FORCE_LIKE | 0 | 0 | 36 | 4 | N/A | 0.0 | N/A | 0.0 | 1.0 |
| both | ABNORMAL_CONNECTION_PATTERN | 4 | 34 | 2 | 0 | 0.105 | 1.0 | 0.19 | 0.944 | 0.0 |
| both | **all types** | 11 | 106 | 38 | 5 | 0.094 | 0.688 | 0.165 | 0.736 | 0.312 |
| both | **anomaly vs normal** | 16 | 24 | 0 | 0 | 0.4 | 1.0 | 0.571 | 1.0 | 0.0 |
