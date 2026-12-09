# NetGuard test report

> **Update 9 December 2026 ([PHASE3_REPORT.md](PHASE3_REPORT.md)):** Stage 3 results: 22 of 24 mandatory requirements verified, F07 and NFR04 partial; F14 withdrawn.

> **Update 8 December 2026 ([PHASE2_REPORT.md](PHASE2_REPORT.md)):** The PCAP scenarios, the new performance method and the Kafka validation test (TC-037) are reported there; this report is the campaign of 4 December 2026.

**The system does not meet its requirements yet.** 14 of 25 requirements are verified, 10 are not met and 1 could not be verified.
All results are from 4 December 2026, after the rollback of PR #14 and #15.

| 36 test cases | Passed | Failed | Blocked | Not run |
|---|---|---|---|---|
| | **23** | **12** | **1** | **0** |

What works: import, flow extraction, streaming, time windows, dashboard, filters, parallel importers and deployment. The platform survives the
crash of an instance.

Most important problems:

1. At 5,000 flows/s the system falls behind at every stage after Kafka, and detections come minutes late ([#34](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/34), [#35](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/35), [#36](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/36)).
2. Imports change each other's alerts, and alerts depend on the order of the flows ([#9](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/9), [#11](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/11), [#12](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/12)).
3. Normal traffic raises alerts all the time, and the analysis only works for a service at 127.1.1.1 ([#27](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/27), [#26](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/26)).
4. The API has no login, no roles and no rate limit ([#19](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/19), [#20](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/20)).
5. Single messages can crash the analysis or stop flow storage for good ([#10](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/10), [#33](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/33), [#31](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/31)).

## 1. Introduction

This is the only authoritative test report. It follows the team's Test Plan version 1.0 (12 October 2026, not stored in this repository) and the
project specification. The tested application is `main` at `7a27ce5`, with the infrastructure changes of this branch. No application code was changed.
Each result names the commit it was measured with; these commits differ only in test scripts and Compose settings.

An earlier test (3–4 December 2026) covered the code before the rollback, baseline `119b7b1`. Its
[evidence](../evidence/final-2026-12-03/) is kept, but it does not describe the current system. The columns named "Before" show its results.

Reports for single topics: [performance](PERFORMANCE_REPORT.md), [resilience](RESILIENCE_REPORT.md), [security](SECURITY_REPORT.md),
[detection quality](DETECTION_QUALITY_REPORT.md). More: [environment](TEST_ENVIRONMENT.md), [test data](TEST_DATA_MANIFEST.md).

## 2. Test procedure summary

All tests ran as scripts on an isolated copy of the platform, with an empty database and empty topics for each stage. The scripts send data
through the real importer and compare Kafka, PostgreSQL, the API and the dashboard. Repeat the campaign with
`scripts/system-test/run-campaign.sh` ([how to run the tests](CI_CD.md)).

All 36 tests were executed again, and no old result was reused. The analysis was restarted before each independent scenario, because it keeps one
state for all data ([#9](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/9)).

## 3. Deviations from the test plan

- **No simulator.** Prepared files replace it as test data. F14 stays not met.
- **No independent tester.** TC-026 needs a team member who did not write the procedure, so it is blocked.
- **Load generator instead of the importer** for TC-021 and TC-022, because the importer cannot send at a steady rate. The importer was measured separately.
- **Two valid load runs instead of the proposed three.** Both fail clearly. The first ran on battery, so only the second counts as formal.
- **Three tests are rated differently than before,** and not because the system changed:

  | Test | Now | Before | Reason |
  |---|---|---|---|
  | TC-009, TC-010 | Passed | Failed | The plan demands a control without alerts only for TC-007 and TC-008. The false alarms are still there and are reported in the [detection quality report](DETECTION_QUALITY_REPORT.md). |
  | TC-030 | Passed | Failed | The plan asks whether the suites run reproducibly, not whether all tests pass |

- **Repeated tests.** The first run of TC-025 did not produce late events, because of the new Kafka key. The script was corrected and the test repeated.
- **Suspended test machine.** Windows suspended the laptop seven times. One load run and one large import were affected. They are invalid and were repeated.

## 4. Test completeness

All 36 planned test cases were carried out, except for the independent part of TC-026. Not tested: real traffic, several physical machines, the failure of
Kafka or PostgreSQL for longer than a few seconds.

## 5. Delays and mitigation

The simulator planned for week 4 does not exist, so the test data was generated separately. The campaign took 3 hours, of which the
machine was suspended for 69 minutes. Duration of each stage without the suspended time:

| Stage | Minutes |
|---|---|
| Module suites | 1 |
| Functional tests | 12 |
| Detection quality | 5 |
| Resilience, with the repeated TC-025 | 17 |
| Security, logs, isolation | 4 |
| Parallel importers | 4 |
| Load tests (1 short, 2 valid, 1 invalid) | 24 |
| Large import | 15 |
| Clean deployment and demonstration | 3 |

The rest was preparation and an aborted import.

## 6. Results

### Functional requirements

| Requirement | Verdict | Before | Reason |
|---|---|---|---|
| F01 Data ingestion | **VERIFIED** | VERIFIED |  |
| F02 Flow extraction | **VERIFIED** | VERIFIED |  |
| F03 Feature extraction | **NOT MET** | NOT MET | Unique hosts and new-connection rate are missing |
| F04 Stream processing | **VERIFIED** | VERIFIED |  |
| F05 Time windows | **VERIFIED** | VERIFIED | The reported window can be wrong |
| F06 Rule-based detection | **NOT MET** | NOT MET | All four types are detected, but normal traffic raises DoS alerts too (TC-008) |
| F07 Second detection method | **VERIFIED** | VERIFIED | Works and is compared with the rules; many false alarms |
| F08 Classification | **VERIFIED** | VERIFIED | Severity HIGH is never used |
| F09 Explainability | **VERIFIED** | VERIFIED |  |
| F10 Database | **NOT MET** | NOT MET | Configuration is not stored |
| F11 REST API | **VERIFIED** | VERIFIED | Fails on very large tables |
| F12 Dashboard | **VERIFIED** | VERIFIED |  |
| F13 Filtering | **VERIFIED** | VERIFIED |  |
| F14 Simulator | **NOT MET** | NOT MET | No simulator. The team removed it from its scope, the specification did not. |
| F15 Traceability | **NOT MET** | NOT MET | No id connects a detection with its input |

### Non-functional requirements

| Requirement | Verdict | Before | Reason |
|---|---|---|---|
| NFR01 5,000 flows/s for 5 minutes | **NOT MET** | NOT MET | No stage behind Kafka keeps up, the importer reaches 1,808 flows/s |
| NFR02 p95 latency at most 3 s | **NOT MET** | NOT MET | No detection within 3 s at 5,000 flows/s |
| NFR03 Scalability | **VERIFIED** | VERIFIED | Two importers work in parallel, but their detections influence each other |
| NFR04 Resilience | **NOT MET** | NOT MET | A crash does not stop the platform, but duplicates change the alerts |
| NFR05 Reproducible deployment | **NOT VERIFIED** | NOT VERIFIED | Deployment works; needs an independent repetition |
| NFR06 API security | **NOT MET** | NOT MET | No login, roles or rate limit |
| NFR07 Testability | **VERIFIED** | NOT MET | All suites run reproducibly; 39 analysis tests fail and 1 has an error |
| NFR08 Observability | **NOT MET** | NOT MET | Errors are logged, flows cannot be followed across modules |
| NFR09 No production dependency | **VERIFIED** | VERIFIED |  |
| NFR10 Documentation | **VERIFIED** | VERIFIED |  |

A requirement counts as verified only if all its tests passed. Its tests and issues are in
[REQUIREMENTS_TRACEABILITY.md](REQUIREMENTS_TRACEABILITY.md).

### Test cases

| Test ID | Requirements | Conditions | Expected | Actual | Status | Before | Evidence | Issue | Comments |
|---|---|---|---|---|---|---|---|---|---|
| TC-001 Valid PCAP/flow input | F01 | PCAP with 4 known flows, CSV, JSONL | Counts and report preserved | 4, 20 and 3,428 flows: same number in the report, Kafka and database | **PASS** | PASS | [functional](../evidence/post-rollback-2026-12-04/functional.json) |  |  |
| TC-002 Invalid import | F01 | Corrupt, empty, unsupported, missing and partly invalid files | Safe rejection, useful error | Every file rejected with a reason code, nothing published; 10 of 18 records accepted from the mixed file | **PASS** | PASS | [functional](../evidence/post-rollback-2026-12-04/functional.json) |  | A partly rejected import exits with 0 unless `--fail-on-rejections` is set. |
| TC-003 Flow model coverage | F02 | PCAP with known packets | All mandatory fields correct | All fields correct in Kafka and PostgreSQL | **PASS** | PASS | [functional](../evidence/post-rollback-2026-12-04/functional.json) |  | Byte counts use the IP layer, as documented. |
| TC-004 Feature formulas | F03 | 11 reference flows | Packets/s, bytes/s, connections, unique ports and hosts, new-connection rate match | The first four match; unique hosts and new-connection rate do not exist | **FAIL** | FAIL | [functional](../evidence/post-rollback-2026-12-04/functional.json) | [#22](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/22) |  |
| TC-005 Streaming integration | F04 | Flows sent at a steady pace | Continuous processing through the broker | Detections appeared during the stream, no backlog, nothing lost | **PASS** | PASS | [functional](../evidence/post-rollback-2026-12-04/functional.json) |  |  |
| TC-006 Window boundaries | F05 | Port series at and just over 1, 10 and 60 s | Windows independent and exact | All eight boundary cases correct | **PASS** | PASS | [functional](../evidence/post-rollback-2026-12-04/functional.json) | [#17](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/17), [#9](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/9) | The analysis was restarted between the cases, because they share one state. The reported window can differ from the evaluated one. |
| TC-007 Port Scan | F06, F14 | Seeded scan and normal control | Scan detected, control clean | 34 matching alerts, none for the control | **PASS** | PASS | [functional](../evidence/post-rollback-2026-12-04/functional.json) | [#26](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/26) | 218 false alarms if the service has another address. Fixtures replace the missing simulator. |
| TC-008 DoS-like/flood | F06, F14 | Four flood variants and normal control | Flood detected, control clean | HTTP flood and held-open connections detected; 3 false alarms on normal traffic | **FAIL** | FAIL | [functional](../evidence/post-rollback-2026-12-04/functional.json) | [#27](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/27), [#28](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/28) | SYN flood missed by both methods; distributed flood missed by the rules. |
| TC-009 Brute Force-like | F06, F14 | Seeded attempts and normal control | Attempts detected, normal retries evaluated | Detected (81 alerts). Normal retries evaluated: they raise 88 false alarms | **PASS** | FAIL | [functional](../evidence/post-rollback-2026-12-04/functional.json) | [#27](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/27), [#26](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/26) | Counted as failed before, because of a clean control that the plan does not demand here. The behaviour is the same. |
| TC-010 Abnormal pattern | F06, F14 | Connection surge, large transfer, normal control | Pattern detected | Connection surge and large transfer both detected; 6 false alarms on normal traffic | **PASS** | FAIL | [functional](../evidence/post-rollback-2026-12-04/functional.json) | [#27](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/27) | As for TC-009: new rating, same behaviour. |
| TC-011 Second method | F07 | Labelled evaluation data | Independent scored decisions | Z-score method found 12 of 16 anomalies, 3 of them only found by it | **PASS** | PASS | [quality](../evidence/post-rollback-2026-12-04/quality.json) |  |  |
| TC-012 Method comparison | F07 | Same 40 labelled blocks for both methods | Both evaluated, confusion matrices published | Both methods compared, see the detection quality report | **PASS** | PASS | [quality](../evidence/post-rollback-2026-12-04/quality.json) |  |  |
| TC-013 Detection schema | F08 | 8,962 stored detections | All mandatory fields, confidence 0–1 | 5,562 detections complete, IDs unique | **PASS** | PASS | [functional](../evidence/post-rollback-2026-12-04/functional.json) |  | The database assigns the ID; the Kafka message has none. |
| TC-014 Explainable alert | F09 | Stored detections | Explanation and measured value | Every detection has both | **PASS** | PASS | [functional](../evidence/post-rollback-2026-12-04/functional.json) |  | The threshold is not stated. |
| TC-015 Persistence and restart | F10 | Database and backend restarted | Flows, configuration, history and detections survive | Flows and detections survive; configuration is not stored | **FAIL** | FAIL | [functional](../evidence/post-rollback-2026-12-04/functional.json) | [#23](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/23) |  |
| TC-016 API endpoints | F11 | 143,630 flows stored | Current, historical, statistical and alert data | All 9 endpoints return valid data | **PASS** | PASS | [functional](../evidence/post-rollback-2026-12-04/functional.json) | [#21](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/21) | No pagination: with 1.3 million flows the API fails. |
| TC-017 Dashboard | F12 | Chromium against the running stack | Traffic, alerts, statistics and details | All views show the database content, new alerts appear without reload | **PASS** | PASS | [functional](../evidence/post-rollback-2026-12-04/functional.json) |  |  |
| TC-018 History filters | F13 | Time, type, severity and source | Correct result sets | All combinations match the database | **PASS** | PASS | [functional](../evidence/post-rollback-2026-12-04/functional.json) |  |  |
| TC-019 Simulator modes | F14 | Repository and Compose | Normal traffic and four anomaly types from a simulator | No simulator exists | **FAIL** | FAIL | [functional](../evidence/post-rollback-2026-12-04/functional.json) | [#18](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/18) | The team closed #18 and removed the simulator from its scope. The specification still demands it. |
| TC-020 End-to-end trace | F15, NFR08 | One import with 35 detections | Input traceable to its detection | 21 of 29 linked to their triggering flow, no correlation id after Kafka | **FAIL** | FAIL | [functional](../evidence/post-rollback-2026-12-04/functional.json) | [#24](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/24), [#25](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/25) |  |
| TC-021 Sustained throughput | NFR01 | 5,100 flows/s for 310 s, three runs | At least 5,000 flows/s for 300 s | 5,101 flows/s offered for 305 s. Analysis 2,248/s, flow storage 4,082/s, detection storage 19 of 1,183/s | **FAIL** | FAIL | [performance-run1](../evidence/post-rollback-2026-12-04/performance-run1.json) | [#34](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/34), [#35](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/35), [#36](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/36) | One analysis and six flow consumer instances. Stopped after the first valid run on mains power, because the failure is conclusive. |
| TC-022 p95 latency | NFR02 | Same runs, plus a 1.5 million flow import | p95 from acceptance to detection at most 3 s | No detection within 3 s at 5,000 flows/s: median 38 s, 905 of 2,480 scans without a detection one minute after the load | **FAIL** | FAIL | [performance-run1](../evidence/post-rollback-2026-12-04/performance-run1.json) | [#35](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/35), [#36](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/36) | At the importer's own speed (1,808 flows/s) it is 0.022 s from Kafka. That rate is too low to count. |
| TC-023 Multiple instances | NFR03 | Two importers at the same time | Both actively process | Ran in parallel for 24.6 s, 47,080 flows and 22,599 detections complete at every stage | **PASS** | PASS | [parallel-importers](../evidence/post-rollback-2026-12-04/parallel-importers.txt) | [#9](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/9) | The requirement is met by two importers. Their detections influence each other. |
| TC-024 Single-instance failure | NFR04 | Importer, analysis and flow consumer killed under load | Platform continues | It continues, no flow lost; 19 flows stored twice after the flow consumer crashed | **PASS** | PASS | [resilience](../evidence/post-rollback-2026-12-04/resilience.json) | [#32](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/32) | The analysis loses its time windows in a crash. |
| TC-025 Delayed/duplicate events | NFR04 | Duplicates, late events, repeated import | Alerts not silently changed | Duplicates raise false alerts, late events hide a scan, flows are stored twice, repeated imports change the alerts | **FAIL** | FAIL | [resilience](../evidence/post-rollback-2026-12-04/resilience.json) | [#32](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/32), [#9](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/9), [#12](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/12) | The intended behaviour was never agreed. |
| TC-026 Clean deployment | NFR05 | Fresh clone, documented procedure | An independent team member deploys the system | A fresh clone was deployed with the documented commands (29 s, images already cached) and processed all demonstration files. No independent person has repeated it | **BLOCKED** | BLOCKED | [clean-deployment](../evidence/post-rollback-2026-12-04/clean-deployment.txt) |  | Needs a team member who did not write the procedure. |
| TC-027 Authentication | NFR06 | No and invalid credentials | 401 or 403 | 200 for every request | **FAIL** | FAIL | [security](../evidence/post-rollback-2026-12-04/security.json) | [#19](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/19) |  |
| TC-028 Authorization | NFR06 | Non-admin requests | Administrative operations refused | The API has no administrative operations and no roles | **FAIL** | FAIL | [security](../evidence/post-rollback-2026-12-04/security.json) | [#19](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/19) | The Django admin site refuses non-staff accounts. |
| TC-029 Validation / API abuse | NFR06 | Malformed, oversized and repeated requests | Validated and limited | Oversized requests refused; two invalid filters cause a 500, no rate limit | **FAIL** | FAIL | [security](../evidence/post-rollback-2026-12-04/security.json) | [#20](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/20), [#21](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/21) |  |
| TC-030 Automated testability | NFR07 | All module suites, local and in CI | Suites run reproducibly | All suites run with one command and give the same result every time | **PASS** | FAIL | [module-suites](../evidence/post-rollback-2026-12-04/module-suites.txt) | [#30](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/30) | The plan asks whether the suites run reproducibly. The analysis suite does, but 39 tests fail and 1 has an error. Its CI jobs stay red. Counted as failed before. |
| TC-031 Operational logs | NFR08 | Import, invalid message, database outage | Errors and flow traceable in the logs | Errors are logged; no id connects the modules, the analysis logs neither datasets nor detections | **FAIL** | FAIL | [security](../evidence/post-rollback-2026-12-04/security.json) | [#24](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/24), [#33](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/33) | An invalid time in a message crashed the analysis once; it restarted. |
| TC-032 No production dependency | NFR09 | Stack on a network without a gateway | Works without external access | Deployment and four imports worked on a network without a gateway | **PASS** | PASS | [security](../evidence/post-rollback-2026-12-04/security.json) |  |  |
| TC-033 Documentation completeness | NFR10 | Documented commands executed | Executable and current | Start, demonstration, Kafka check, module and system tests executed as documented; outdated parts corrected first | **PASS** | PASS | [clean-deployment](../evidence/post-rollback-2026-12-04/clean-deployment.txt) |  |  |
| TC-034 Quality evaluation | F06, F07 | 40 labelled blocks, 24 normal | All quality metrics measured | Measured for both methods; every normal block raises an alert | **PASS** | PASS | [quality](../evidence/post-rollback-2026-12-04/quality.json) | [#27](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/27) | Passes because the plan asks for the measurement. The team has set no thresholds. |
| TC-035 Configurable thresholds | F06, F09 | Port-scan threshold 10 → 5 → 10 | Decisions and evidence change | As expected | **PASS** | PASS | [functional](../evidence/post-rollback-2026-12-04/functional.json) |  | The threshold is in the source code, so a change needs a new image. |
| TC-036 Severity/confidence validity | F08, F10 | 9,187 stored detections | Valid values, bounded, retrievable | 5,736 detections, all valid and identical in the API | **PASS** | PASS | [functional](../evidence/post-rollback-2026-12-04/functional.json) | [#29](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/29) | HIGH is never used. |

The checks, commit and time of every test are in [TEST_CASE_RESULTS.md](TEST_CASE_RESULTS.md).

### Module suites

| Suite | Result |
|---|---|
| Importer | 185 passed |
| Contracts | 11 passed |
| Kafka integration | 2 passed |
| Backend | 11 passed |
| Frontend | 43 passed, lint and build ok |
| Analysis | **39 failures and 1 error** ([#30](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/30)) |
| Known defects [#9](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/9), [#10](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/10) | **Both reproduced.** This is no regular suite: it fails as long as the defects exist. |

### Compared with the code before the rollback

| | Before (`119b7b1`) | Now (`7a27ce5`) |
|---|---|---|
| State of the analysis | One per dataset | One for all data |
| Order of the flows | Sorted by the importer | Not fixed |
| Distribution in Kafka | By dataset | By source address |
| Supported analysis instances | 6 | **1** |
| Analysed flows/s under load | 5,100 | **2,248** |
| Stored flows/s under load | 5,098 | **4,082** |
| Stored detections/s under load | 12.5 | 19 |
| p95 latency from Kafka at 5,000 flows/s | 0.02 s | **over 149 s** |
| Importer throughput | 2,758 flows/s | 1,808 flows/s |
| First flow in Kafka (1.5 million flows) | 57.9 s | **2.5 s** |
| Importer memory | 1,554 MiB | **67 MiB** |
| F1 of rules / statistics | 0.344 / 0.193 | 0.338 / 0.182 |
| Open defects | | [#9](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/9), [#10](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/10), [#11](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/11) are open again |

The performance numbers were measured with different numbers of analysis instances and possibly a different power state. The differences are therefore
not caused by the rollback alone. Details: [PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md).

## 7. Residual risks

- Users may ignore alerts, because most of them are false.
- The same data can give different alerts, depending on what was imported before.
- Anyone who reaches the API can read all stored data.
- Under load, detections appear in the dashboard hours late or never.
- One broken message can stop flow storage, and nobody is alerted.

All known problems: [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).

## 8. Testing deliverables

| Deliverable | Location |
|---|---|
| Results and evidence | [evidence folder](../evidence/post-rollback-2026-12-04/), machine-readable: [summary.json](../evidence/post-rollback-2026-12-04/summary.json) |
| Evidence from before the rollback | [final-2026-12-03](../evidence/final-2026-12-03/) |
| Test scripts and data generator | [scripts/system-test](../../scripts/system-test/) |
| CI workflows | [.github/workflows](../../.github/workflows/) |
| Demonstration | [DEMO.md](DEMO.md) |

## 9. Current test status

The campaign is finished. Open work by area:

| Area | Issues |
|---|---|
| Analysis | [#9](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/9), [#10](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/10), [#11](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/11), [#12](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/12), [#17](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/17), [#22](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/22), [#26](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/26), [#27](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/27), [#28](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/28), [#29](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/29), [#30](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/30), [#33](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/33), [#35](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/35) |
| Importer | [#36](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/36), and [#11](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/11) together with Analysis |
| Backend | [#19](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/19), [#20](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/20), [#21](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/21), [#23](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/23), [#25](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/25), [#31](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/31), [#32](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/32), [#34](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/34) |
| Contracts, with Analysis and Backend | [#24](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/24) |
| DevOps | Kafka distribution for [#11](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/11), [#35](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/35), once Analysis has decided how to share the work |
| Any team member who did not write the procedure | TC-026: deploy the system with the README |

Decisions the team still has to make:

- Limits for detection quality.
- Rules for late, duplicate and repeated messages.
- What "data acceptance" means in NFR02.
- Whether F14 may be dropped although the specification demands it.
- Sign-off of this report. It has not been given.

## 10. Conclusions

The platform runs end to end and can be deployed with one procedure. It cannot be released as a system that meets the specification. The
failed tests should be run again after the issues are fixed.

---

## Targeted verification: importer optimization (2026-12-05)

Branch `test/importer-optimization-verification` (candidate commit `597a411`) was verified independently.
Full report: [IMPORTER_OPTIMIZATION_REPORT.md](IMPORTER_OPTIMIZATION_REPORT.md).

**Changes to issue status** (candidate branch only; not yet in main):

| Issue | Previous status | Candidate branch status |
|---|---|---|
| [#36](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/36) — Importer throughput | Not met (1,808 flows/s) | **RESOLVED** — 41,968–48,292 flows/s measured in two independent runs |
| [#11](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/11) — Flow ordering | Open | **PARTIALLY IMPROVED** — dataset key mode stops cross-partition reordering within one import; it does not order flows within PCAP datasets or isolate Analysis state |

No other test case status changed. NFR01 and NFR02 system-level compliance are not affected by the importer optimization alone.
