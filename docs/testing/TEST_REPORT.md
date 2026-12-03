# NetGuard test report

**The system does not meet its requirements yet.** 13 of 25 requirements are verified, 11 are not met and 1 could not be verified.
The campaign is complete with one blocked test.

| 36 test cases | Passed | Failed | Blocked | Not run |
|---|---|---|---|---|
| | **20** | **15** | **1** | **0** |

What works: import, flow extraction, streaming, time windows, dashboard, filters and deployment. The platform survives the crash
of an instance.

Most important problems:

1. Normal traffic raises alerts all the time, and the analysis only works for a service at 127.1.1.1 ([#27](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/27), [#26](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/26)).
2. The API has no login, no roles and no rate limit ([#19](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/19), [#20](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/20)).
3. Detections are stored at 13 per second instead of 400, so NFR01 is not met ([#34](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/34)).
4. One message that is not JSON stops flow storage for good ([#31](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/31)).
5. The traffic simulator is missing ([#18](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/18)).

## 1. Introduction

This report covers the final system test of 3–4 December 2026. It follows the team's Test Plan
version 1.0 (12 October 2026, not stored in this repository) and the project specification. It is
the only authoritative test report. The tested version is `fd03ddd`: `main` at `119b7b1` plus the infrastructure changes of this
campaign. No application code was changed. Repeated tests used later commits that changed only test scripts and documents; each result
names its commit.

Reports for single topics: [performance](PERFORMANCE_REPORT.md), [resilience](RESILIENCE_REPORT.md), [security](SECURITY_REPORT.md),
[detection quality](DETECTION_QUALITY_REPORT.md). More: [environment](TEST_ENVIRONMENT.md), [test data](TEST_DATA_MANIFEST.md).

## 2. Test procedure summary

All tests ran as scripts on an isolated copy of the platform, with an empty database and empty topics for each stage. The scripts send data
through the real importer and compare Kafka, PostgreSQL, the API and the dashboard. Pass criteria were set before the results
were known. Repeat the campaign with `scripts/system-test/run-campaign.sh` ([how to run the tests](CI_CD.md)).

## 3. Deviations from the test plan

- **No simulator.** Prepared files replace it as test data. F14 stays not met.
- **No independent tester.** TC-026 needs a team member who did not write the procedure, so it is blocked.
- **Load generator instead of the importer** for TC-021 and TC-022, because the importer cannot send at a steady rate. The importer was measured separately.
- **Strict control in TC-008 to TC-010:** an alert on normal traffic is a failure. The plan demands a clean control only for
  TC-007 and TC-008. Without this criterion, TC-009 and TC-010 would pass.
- **Repeated tests.** Mistakes in the test scripts were corrected, and these parts were run again:

  | Test | Reason |
  |---|---|
  | TC-032 | The first runs moved running containers to another network, which broke Kafka connections |
  | Importer measurement | The importer container could not read a temporary folder |
  | TC-011, TC-012, TC-034 | F1 was calculated from rounded values |
  | EXP-01, EXP-02 | EXP-01 had a programming error |

  The other results come from the first complete run. In trial runs before it, wrong expectations in the scripts were corrected:
  TC-003 (byte counts without Ethernet headers, as documented), TC-004 (read an old window) and TC-035 (order across partitions).
- **The Kafka smoke test** joined the test broker to the network of the normal stack for a short time. The broker was removed, no data changed, and
  the script is corrected.

## 4. Test completeness

All 36 planned test cases were carried out, except for the independent part of TC-026. Not tested: real traffic, several physical machines, the failure of
Kafka or PostgreSQL for longer than a few seconds.

## 5. Delays and mitigation

The simulator planned for week 4 does not exist, so the test data was generated separately. No other schedule information was available.

## 6. Results

### Functional requirements

| Requirement | Verdict | Reason |
|---|---|---|
| F01 Data ingestion | **VERIFIED** |  |
| F02 Flow extraction | **VERIFIED** |  |
| F03 Feature extraction | **NOT MET** | Unique hosts and new-connection rate are missing |
| F04 Stream processing | **VERIFIED** |  |
| F05 Time windows | **VERIFIED** | The reported window can be wrong |
| F06 Rule-based detection | **NOT MET** | All four types are detected, but normal traffic raises alerts too |
| F07 Second detection method | **VERIFIED** | Works and is compared with the rules; many false alarms |
| F08 Classification | **VERIFIED** | Severity HIGH is never used |
| F09 Explainability | **VERIFIED** |  |
| F10 Database | **NOT MET** | Configuration is not stored |
| F11 REST API | **VERIFIED** | Fails on very large tables |
| F12 Dashboard | **VERIFIED** |  |
| F13 Filtering | **VERIFIED** |  |
| F14 Simulator | **NOT MET** | No simulator |
| F15 Traceability | **NOT MET** | No id connects a detection with its input |

### Non-functional requirements

| Requirement | Verdict | Reason |
|---|---|---|
| NFR01 5,000 flows/s for 5 minutes | **NOT MET** | Detections are stored too slowly, the importer reaches 2,758 flows/s |
| NFR02 p95 latency at most 3 s | **NOT MET** | 0.02 s from Kafka, minutes from the importer |
| NFR03 Scalability | **VERIFIED** |  |
| NFR04 Resilience | **NOT MET** | A crash does not stop the platform, but duplicates change the alerts |
| NFR05 Reproducible deployment | **NOT VERIFIED** | Deployment works; needs an independent repetition |
| NFR06 API security | **NOT MET** | No login, roles or rate limit |
| NFR07 Testability | **NOT MET** | All suites run, the analysis suite fails |
| NFR08 Observability | **NOT MET** | Errors are logged, flows cannot be followed across modules |
| NFR09 No production dependency | **VERIFIED** |  |
| NFR10 Documentation | **VERIFIED** |  |

A requirement counts as verified only if all its tests passed. Its tests and issues are in
[REQUIREMENTS_TRACEABILITY.md](REQUIREMENTS_TRACEABILITY.md).

### Test cases

| Test ID | Requirements | Conditions | Expected | Actual | Status | Evidence | Issue | Comments |
|---|---|---|---|---|---|---|---|---|
| TC-001 Valid PCAP/flow input | F01 | PCAP with 4 known flows, CSV, JSONL | Counts and report preserved | 4, 20 and 3,428 flows: same number in the report, Kafka and database | **PASS** | [functional](../evidence/final-2026-12-03/functional.json) |  |  |
| TC-002 Invalid import | F01 | Corrupt, empty, unsupported, missing and partly invalid files | Safe rejection, useful error | Every file rejected with a reason code, nothing published; 10 of 18 records accepted from the mixed file | **PASS** | [functional](../evidence/final-2026-12-03/functional.json) |  | A partly rejected import exits with 0 unless `--fail-on-rejections` is set. |
| TC-003 Flow model coverage | F02 | PCAP with known packets | All mandatory fields correct | All fields correct in Kafka and PostgreSQL | **PASS** | [functional](../evidence/final-2026-12-03/functional.json) |  | Byte counts use the IP layer, as documented. |
| TC-004 Feature formulas | F03 | 11 reference flows | Packets/s, bytes/s, connections, unique ports and hosts, new-connection rate match | The first four match; unique hosts and new-connection rate do not exist | **FAIL** | [functional](../evidence/final-2026-12-03/functional.json) | [#22](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/22) |  |
| TC-005 Streaming integration | F04 | Flows sent at a steady pace | Continuous processing through the broker | Detections appeared during the stream, no backlog, nothing lost | **PASS** | [functional](../evidence/final-2026-12-03/functional.json) |  |  |
| TC-006 Window boundaries | F05 | Port series at and just over 1, 10 and 60 s | Windows independent and exact | All eight boundary cases correct | **PASS** | [functional](../evidence/final-2026-12-03/functional.json) | [#17](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/17) | The reported window can differ from the evaluated one. |
| TC-007 Port Scan | F06, F14 | Seeded scan and normal control | Scan detected, control clean | 41 matching alerts, none for the control | **PASS** | [functional](../evidence/final-2026-12-03/functional.json) | [#26](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/26) | 189 false alarms if the service has another address. Fixtures replace the missing simulator. |
| TC-008 DoS-like/flood | F06, F14 | Four flood variants and normal control | Flood detected, control clean | HTTP flood and held-open connections detected; 1 false alarm on normal traffic | **FAIL** | [functional](../evidence/final-2026-12-03/functional.json) | [#27](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/27), [#28](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/28) | SYN flood missed by both methods; distributed flood missed by the rules. |
| TC-009 Brute Force-like | F06, F14 | Seeded attempts and normal control | Attempts detected, normal retries evaluated | Detected (89 alerts), but normal traffic raises 96 alerts | **FAIL** | [functional](../evidence/final-2026-12-03/functional.json) | [#27](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/27), [#26](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/26) | The plan does not demand a clean control here. It was set as a criterion before the test. |
| TC-010 Abnormal pattern | F06, F14 | Connection surge, large transfer, normal control | Pattern detected | Both detected; 7 false alarms on normal traffic | **FAIL** | [functional](../evidence/final-2026-12-03/functional.json) | [#27](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/27) | As for TC-009, the clean control is this campaign's own criterion. |
| TC-011 Second method | F07 | Labelled evaluation data | Independent scored decisions | Z-score method found 13 of 16 anomalies, 4 of them only found by it | **PASS** | [quality](../evidence/final-2026-12-03/quality.json) |  |  |
| TC-012 Method comparison | F07 | Same 40 labelled blocks for both methods | Both evaluated, confusion matrices published | Done, see the detection quality report | **PASS** | [quality](../evidence/final-2026-12-03/quality.json) |  |  |
| TC-013 Detection schema | F08 | 8,962 stored detections | All mandatory fields, confidence 0–1 | All complete, IDs unique | **PASS** | [functional](../evidence/final-2026-12-03/functional.json) |  | The database assigns the ID; the Kafka message has none. |
| TC-014 Explainable alert | F09 | Stored detections | Explanation and measured value | Every detection has both | **PASS** | [functional](../evidence/final-2026-12-03/functional.json) |  | The threshold is not stated. |
| TC-015 Persistence and restart | F10 | Database and backend restarted | Flows, configuration, history and detections survive | Flows and detections survive; configuration is not stored | **FAIL** | [functional](../evidence/final-2026-12-03/functional.json) | [#23](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/23) |  |
| TC-016 API endpoints | F11 | 143,630 flows stored | Current, historical, statistical and alert data | All 9 endpoints return valid data | **PASS** | [functional](../evidence/final-2026-12-03/functional.json) | [#21](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/21) | No pagination: with 1.3 million flows the API fails. |
| TC-017 Dashboard | F12 | Chromium against the running stack | Traffic, alerts, statistics and details | All views show the database content, new alerts appear without reload | **PASS** | [functional](../evidence/final-2026-12-03/functional.json) |  |  |
| TC-018 History filters | F13 | Time, type, severity and source | Correct result sets | All combinations match the database | **PASS** | [functional](../evidence/final-2026-12-03/functional.json) |  |  |
| TC-019 Simulator modes | F14 | Repository and Compose | Normal traffic and four anomaly types from a simulator | No simulator exists | **FAIL** | [functional](../evidence/final-2026-12-03/functional.json) | [#18](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/18) | Not part of this campaign's scope. |
| TC-020 End-to-end trace | F15, NFR08 | One import with 35 detections | Input traceable to its detection | 4 of 35 linked to their triggering flow, no correlation id after Kafka | **FAIL** | [functional](../evidence/final-2026-12-03/functional.json) | [#24](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/24), [#25](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/25) |  |
| TC-021 Sustained throughput | NFR01 | 5,100 flows/s for 310 s, three runs | At least 5,000 flows/s for 300 s | Analysis and flow storage keep up in all runs; detection storage reaches 13 of 400/s | **FAIL** | [performance](../evidence/final-2026-12-03/performance-run1.json) | [#34](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/34), [#35](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/35), [#36](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/36) | Six analysis and six flow consumer instances. |
| TC-022 p95 latency | NFR02 | Same runs, plus a 1.5 million flow import | p95 from acceptance to detection at most 3 s | 0.02 s from Kafka; minutes from the importer | **FAIL** | [performance](../evidence/final-2026-12-03/performance-run1.json) | [#36](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/36) | Acceptance is measured at the importer, the only entry point of the system. |
| TC-023 Multiple instances | NFR03 | Two importers at the same time | Both actively process | Ran in parallel, 47,080 flows complete at every stage | **PASS** | [parallel](../evidence/final-2026-12-03/parallel-importers.txt) |  |  |
| TC-024 Single-instance failure | NFR04 | Importer, analysis and flow consumer killed under load | Platform continues | It continues, nothing lost | **PASS** | [resilience](../evidence/final-2026-12-03/resilience.json) |  | Failed before this campaign: the analysis had no restart policy. |
| TC-025 Delayed/duplicate events | NFR04 | Duplicates, late events, repeated import | Alerts not silently changed | Duplicates raise false alerts, late events hide a scan, flows are stored twice | **FAIL** | [resilience](../evidence/final-2026-12-03/resilience.json) | [#32](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/32), [#12](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/12) | The intended behaviour was never agreed. |
| TC-026 Clean deployment | NFR05 | Fresh clone, documented procedure | An independent team member deploys the system | A fresh clone was deployed with the documented commands (24 s, images already cached) and processed all demonstration files. No independent person has repeated it. | **BLOCKED** | [deployment](../evidence/final-2026-12-03/clean-deployment.txt) |  | Needs a team member who did not write the procedure. |
| TC-027 Authentication | NFR06 | No and invalid credentials | 401 or 403 | 200 for every request | **FAIL** | [security](../evidence/final-2026-12-03/security.json) | [#19](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/19) |  |
| TC-028 Authorization | NFR06 | Non-admin requests | Administrative operations refused | The API has no administrative operations and no roles | **FAIL** | [security](../evidence/final-2026-12-03/security.json) | [#19](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/19) | The Django admin site refuses non-staff accounts. |
| TC-029 Validation / API abuse | NFR06 | Malformed, oversized and repeated requests | Validated and limited | Oversized requests refused; two invalid filters cause a 500, no rate limit | **FAIL** | [security](../evidence/final-2026-12-03/security.json) | [#20](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/20), [#21](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/21) |  |
| TC-030 Automated testability | NFR07 | All module suites, local and in CI | Suites run reproducibly | All suites run with one command; the analysis suite fails with 39 failures and 1 error | **FAIL** | [modules](../evidence/final-2026-12-03/module-suites.txt) | [#30](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/30) | The other suites pass, locally and in CI. |
| TC-031 Operational logs | NFR08 | Import, invalid message, database outage | Errors and flow traceable in the logs | Errors are logged; no id connects the modules, and the analysis does not log its detections | **FAIL** | [security](../evidence/final-2026-12-03/security.json) | [#24](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/24) |  |
| TC-032 No production dependency | NFR09 | Stack on a network without a gateway | Works without external access | Deployment and four imports worked on a network without a gateway | **PASS** | [security](../evidence/final-2026-12-03/security.json) |  |  |
| TC-033 Documentation completeness | NFR10 | Documented commands executed | Executable and current | Start, demonstration, Kafka check, module and system tests executed as documented; outdated parts corrected first | **PASS** | [deployment](../evidence/final-2026-12-03/clean-deployment.txt) |  |  |
| TC-034 Quality evaluation | F06, F07 | 40 labelled blocks, 24 normal | All quality metrics measured | Measured for both methods; every normal block raises an alert | **PASS** | [quality](../evidence/final-2026-12-03/quality.json) | [#27](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/27) | Passes because the plan asks for the measurement. The team has set no thresholds. |
| TC-035 Configurable thresholds | F06, F09 | Port-scan threshold 10 → 5 → 10 | Decisions and evidence change | As expected | **PASS** | [functional](../evidence/final-2026-12-03/functional.json) |  | The threshold is in the source code, so a change needs a new image. |
| TC-036 Severity/confidence validity | F08, F10 | 9,187 stored detections | Valid values, bounded, retrievable | All valid and identical in the API | **PASS** | [functional](../evidence/final-2026-12-03/functional.json) | [#29](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/29) | HIGH is never used. |

### Performance

Three runs of 310 s at 5,100 flows/s, with 6 analysis and 6 flow consumer instances:

| Run | Flows analysed/s | Flows stored/s | Detections created/s | Detections stored/s | p95 from Kafka |
|---|---|---|---|---|---|
| 1 | 5,100 | 5,098 | 401 | **12.5** | 0.02 s |
| 2 | 5,099 | 5,104 | 401 | **12.8** | 0.022 s |
| 3 | 5,101 | 5,100 | 401 | **12.5** | 0.021 s |

Details: [PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md).

### Module suites

| Suite | Result |
|---|---|
| Importer | 211 passed |
| Contracts | 11 passed |
| Kafka integration | 2 passed |
| Backend | 11 passed |
| Frontend | 43 passed, lint and build ok |
| Analysis | **39 failures and 1 error** ([#30](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/issues/30)) |

### CI

`CI` runs for every pull request: all suites above, Compose checks, image builds and the end-to-end smoke test. Everything passes except the three
failing analysis modules. The longer `System test campaign` workflow starts on demand.
It [ran once](https://github.com/Krecikkko/TUL_CompetenceProject_NetGuard/actions/runs/47226999968) on GitHub. All 32 recorded tests had the same
status as on the test machine, so the run is red because of the known defects.

## 7. Residual risks

- Users may ignore alerts, because most of them are false.
- Anyone who reaches the API can read all stored data.
- Under load, detections appear in the dashboard hours late or never.
- One broken message can stop flow storage, and nobody is alerted.

All known problems: [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).

## 8. Testing deliverables

| Deliverable | Location |
|---|---|
| Results and evidence | [evidence folder](../evidence/final-2026-12-03/), machine-readable: [summary.json](../evidence/final-2026-12-03/summary.json) |
| Test scripts and data generator | [scripts/system-test](../../scripts/system-test/) |
| CI workflows | [.github/workflows](../../.github/workflows/) |
| Demonstration | [DEMO.md](DEMO.md) |

## 9. Current test status

The campaign is finished. Still open:

- TC-026 by an independent team member.
- Team decisions: limits for detection quality, and rules for late and duplicate messages.
- Sign-off by the team. It has not been given.

## 10. Conclusions

The platform runs end to end and can be deployed with one procedure. It cannot be released as a system that meets the specification. The
failed tests should be run again after the issues are fixed.
