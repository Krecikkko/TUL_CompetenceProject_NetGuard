# Phase 2: simplified testing and PCAP demonstrations

> **Superseded on 9 December 2026 by [PHASE3_REPORT.md](PHASE3_REPORT.md).** The verdicts and known failures below
> describe the state after Stage 2. Most of them were resolved in Stage 3 (rule-based Abnormal, TC-004, TC-006, TC-031,
> TC-037, #9, NFR01). This report is kept as history.

Executed 8 December 2026 on base commit `46dbbec` plus the uncommitted Phase 2 changes, on one machine (WSL2, Docker).
All system tests ran on the isolated Compose project `netguard-systest`; the demonstration was verified on
`netguard-systest-demo`. The normal stack was not touched. Evidence: [docs/evidence/phase2-2026-12-08](../evidence/phase2-2026-12-08/).
Commands: [CI_CD.md](CI_CD.md). Captures: [TEST_DATA_MANIFEST.md](TEST_DATA_MANIFEST.md). Demonstration: [DEMO.md](DEMO.md).

The formal specification was not available. Requirement identifiers are used as in the Test Plan; their full wording
was not checked against this report.

## 1. What changed

| Area | Change |
|---|---|
| Analysis configuration | `Config.serviceIp = os.getenv("NETGUARD_SERVICE_IP", "184.0.48.150")`; `compose.yaml` passes the variable (default unchanged). No detector code or threshold changed. |
| Scenario catalogue | [scenarios.json](../../scripts/system-test/scenarios.json): captures (path, size, SHA-256, provenance, limitations) and scenarios (serviceIp, expected type/method/hosts, known failures). Used by the tests and the demonstration. |
| Scenario runner | [scenario.py](../../scripts/system-test/scenario.py): restart + verify serviceIp, real importer, bounded wait, evaluation of this import only. |
| Synthetic capture | [make_abnormal_pcap.py](../../scripts/system-test/make_abnormal_pcap.py): deterministic, offline, marked synthetic. |
| Multiple importers | [split_pcap.py](../../scripts/system-test/split_pcap.py): split by connection, packets and timestamps unchanged. |
| Performance | [perf_pcap.py](../../scripts/system-test/perf_pcap.py): bigFlows.pcap through 1–4 real importers; publication, analysis and storage measured separately. Replaces the synthetic Kafka load for NFR01/NFR02. |
| Demonstration | [run_demo.py](../../scripts/run_demo.py): menu and direct execution on the same catalogue and runner. |
| Campaign | [run-campaign.sh](../../scripts/system-test/run-campaign.sh): new stages `scenarios`, `scenario:NAME`, `resilience` (PCAP + kill), `parallel` (split capture), `perf-diagnostic`, `performance`; old resilience suite as `resilience-extended`. |
| Existing cases | Port-scan test data sized from `Config.PortConnectedTresh` instead of the old fixed 10/20/50 (TC-004, -005, -006, -015, -017, -025, -031, -035, EXP-01/02, load probes). TC-037 (invalid Kafka messages) added; TC-031 now records and recovers from the analysis crash loop it triggers. |
| Analysis tests | `known_defects/ProfileLifecycleTests.py` removed (see §4); `ProfileRegressionTests.py` added to the regular suite; `known_defects/DatasetIsolationTests.py` data sized from the threshold. AlertTests and DetectionTests unchanged. |

## 2. PCAP scenarios

`scenario.py` on the isolated stack. Analysis restarted with the scenario's serviceIp before every scenario.

| Scenario | Capture | serviceIp | Expected | Result | Relevant detections | Observations |
|---|---|---|---|---|---|---|
| smoke | dns.cap | 184.0.48.150 | none | **PASS** | – | 19 flows, 0 detections |
| normal | smallFlows.pcap | 184.0.48.150 | none | **PASS** | – | 1,321 flows; 8 detections on unlabelled traffic: 3 PORT_SCAN, 1 DOS_LIKE (rule), 4 ABNORMAL (statistical); 18 non-IP frames rejected |
| slowloris | Slowloris (original) | 192.168.1.100 | DOS_LIKE, RULE | **PASS** | 8 RULE (192.168.1.101 → .100) | 30,847 flows; 17,515 non-IP frames rejected; also 12 BRUTE_FORCE_LIKE (rule) and 51 statistical ABNORMAL |
| brute-https | Brute HTTPS | 184.0.48.150 | BRUTE_FORCE_LIKE, RULE | **FAIL** (known: unsuitable input data) | 0 | 50,550 flows; 85 statistical ABNORMAL; 3 frames rejected |
| synscan | synscan.pcapng | 64.13.134.52 | PORT_SCAN, RULE | **PASS** | 12 RULE (172.16.0.8 → 64.13.134.52) | none |
| abnormal (rule) | synthetic surge | 198.18.0.10 | ABNORMAL, RULE | **FAIL** (known: implementation) | 0 RULE | 21 STATISTICAL in the surge interval, 3 outside (baseline noise) |
| statistical | synthetic surge | 198.18.0.10 | ABNORMAL, STATISTICAL | **PASS** | 21 STATISTICAL | 3 statistical detections outside the surge (baseline host 198.18.1.8); no rule alerts of any type |
| multi-importer | Slowloris split in 2 | 192.168.1.100 | DOS_LIKE, RULE | **PASS** | 8 RULE | see §6 |
| resilience | Slowloris + kill | 192.168.1.100 | DOS_LIKE, RULE | **PASS** | 10 RULE | see §7 |

Every passing anomaly scenario also passed the field checks (type, rule, source/destination, severity, confidence in
[0, 1], timestamps with zone, window, explanation, numeric feature value) and found the detection through the API with
its time window. All flows and detections of each import reached Kafka and PostgreSQL in equal numbers.

**Brute HTTPS.** The detector counts, per client and 1/10/60 s window, the connections the service closes (FIN/RST) from
one service port. Replaying the importer output of this capture offline through the unmodified analysis code gives at
most 3 / 4 / 15 (the Phase 1 audit: 2 / 5 / 16) against thresholds > 5 / > 20 / > 60. The capture therefore cannot
trigger the rule under the current configuration. This is a mismatch between data and configuration, not evidence that
the algorithm is broken. Neither the thresholds nor the capture were changed; rerun `scenario.py brute-https` after
detector or data changes.

**Abnormal, rule-based.** `FlowHandler.ClassifyFlow` evaluates the rule-based Abnormal checks only if
`flowData.shouldSendPatternAlerts[i]` is True, and nothing sets it. The same flag disables the per-rule statistical
checks in `DetectAttack`. The statistical PASS does **not** show that the rule-based detector satisfies F06.

## 3. Detection quality

- **Same input, both methods (PCAP).** In every capture, the expected rule types were found only by RULE and the
  Abnormal surge only by STATISTICAL (the per-rule statistical path is disabled). The PCAP captures have no per-flow
  labels, so no precision/recall is computed for them; their extra detections are listed above as observations.
- **Labelled fixtures** (quality stage, TC-011/-012/-034, 40 blocks × 4 types, held-out set, serviceIp 127.1.1.1; all
  PASS as measurements, since the team has set no minimum):

  | Type | Rule-based P / R / F1 / FPR | Statistical P / R / F1 / FPR |
  |---|---|---|
  | PORT_SCAN | 1.00 / 0.75 / 0.857 / 0.00 | – / 0 / – / 0 |
  | DOS_LIKE | 0.667 / 0.50 / 0.571 / 0.028 | – / 0 / – / 0 |
  | BRUTE_FORCE_LIKE | 0.40 / 0.50 / 0.444 / 0.083 | – / 0 / – / 0 |
  | ABNORMAL_CONNECTION_PATTERN | – / 0 / – / 0 | 0.095 / 0.50 / 0.16 / 0.528 |

  Known false positives: 3 BRUTE_FORCE_LIKE in the labelled normal control (TC-009), 19 statistical Abnormal in normal
  blocks. Details: `quality.json`, `quality-results.json`.
- The synthetic Abnormal capture is a deterministic functional check, not a real-world quality benchmark.

## 4. Analysis tests and the known-defects suite

| Suite | Result |
|---|---|
| analysis (AlertTests 16, BasicTests 2, DetectionTests 3, KafkaBatchTests 3, ProfileRegressionTests 3, StressTests 1) | 28 passed |
| importer / contracts / kafka / backend / frontend | 190 / 11 / 2 / 20 / 44 passed |
| known-defects (DatasetIsolationTests, #9) | fails as intended: 6 subtest failures, "detections differ" |

- **ProfileLifecycleTests.py removed.** 7 tests errored with `AttributeError` (`AccesedPortsAmount`, `PSHAmount` no
  longer exist). They checked the former sliding-window design: a profile exists exactly while flows of it are in a window
  queue, and window counters equal the queue length. The current tumbling windows never trim the queues and drop idle
  profiles at the 60 s rollover, so those invariants no longer apply. The still meaningful part (the recorded KeyError input of
  #10 in three orders; no exception across window expiry; a service flow is accounted to the client) is kept as
  `Tests/ProfileRegressionTests.py`. It passes and runs in the regular suite and CI.
- **DatasetIsolationTests kept.** Before Phase 2 two of its tests failed only because their scans were sized for the old
  10-port threshold. The data is now derived from `Config.PortConnectedTresh`; all three tests reproduce #9 again.

## 5. Kafka message validation (TC-037)

Schema validation is commented out in `consume_flows.py` and `consume_detections.py` at `46dbbec`. It was not
restored. Each invalid message below was followed by a valid message on the same partition.

| Invalid message | Stored? | Later valid message stored? | Consumer effect |
|---|---|---|---|
| flow: JSON array | no | yes | **analysis crash loop** (TypeError), stuck |
| flow: `protocol` missing | no | **no** | **flow consumer crash loop** (KeyError), stuck |
| flow: protocol `XYZ` | **yes** | yes | – |
| flow: unknown extra property | **yes** | yes | **analysis crash loop** (unexpected keyword) |
| flow: src_port 70000 | **yes** | yes | – |
| flow: `packets` as text | no | **no** | **flow consumer crash loop**, stuck |
| flow: invalid IP | no | **no** | **flow consumer crash loop**, stuck |
| flow: not JSON | no | **no** | **both consumers crash loop** |
| flow: `start_time` "broken" (TC-031) | no | yes | **analysis crash loop** (ValueError), stuck |
| detection: severity EXTREME, confidence 7.0 | **yes** | yes | – |
| detection: type outside enum | **yes** | yes | – |
| detection: `explanation` missing | no | yes | handled |

"Stuck" means the consumer restarts on the same offset (Docker restart policy) and processes nothing after it until
someone moves its offset. Contract-invalid values are persisted. Passing standalone contract tests (`contracts` suite)
does not show that the running consumers enforce the contract. Limitation recorded for F04, NFR04 and NFR06.

## 6. Multiple importers (NFR03)

The Slowloris capture was split by connection into 52,404 and 51,152 packets (≈ 9.7k / 9.4k connections). Two importers
ran at the same time (4.7 s overlap) with one dataset id and delivered 15,632 + 15,215 flows. The multiset of
flows in Kafka is identical to one importer on the whole file (30,847). All flows were stored, and DOS_LIKE (rule) was still
detected for the scenario hosts. Additional detections differ from the single run (58 vs 71 in total), because the
arrival order changes the analysis state (#11).

## 7. Resilience (NFR04)

The analysis was killed (SIGKILL) after 18,349 published Slowloris flows. Docker restarted it after ≈ 2 s; all 30,847
flows were analysed and stored, and DOS_LIKE was still detected. Processing was interrupted during the restart, and the
in-memory windows and statistics were lost. Reprocessing the uncommitted batch doubled the BRUTE_FORCE_LIKE alerts
(24 vs 12). Recovery from one crash is shown; uninterrupted availability is not. The poison messages of §5 stop
processing permanently, so **NFR04 is not met**.

## 8. Performance (NFR01, NFR02)

bigFlows.pcap (42,755 flows per import) through real importers, one analysis and one flow consumer instance; separate
dataset id per import (stored rows have no unique key, so nothing is deduplicated).

| Run | Importers | Published flows/s | Analysed flows/s | Stored flows/s | Processing delay p50 / p95 / max |
|---|---|---|---|---|---|
| diagnostic | 1 × 1 import | 2,521 avg | 2,195 avg (kept up) | 2,347 avg | 0 / 0 / 0.6 s |
| diagnostic | 3 × 1 import | 4,950 avg (best 10 s: 6,606) | 4,339 avg (best 10 s: 4,793) | 4,339 avg | – / 0.41 / 1.9 s |
| **formal** | 4 × repeated, 316 s, 32 imports, 1,368,160 flows | **4,348** (best 300 s) | **2,444** (best 300 s; best 10 s: 5,044) | **4,264** (best 300 s) | 41.9 / **132.6** / 148 s |

- **NFR01: FAIL.** The analysis sustained 2,444 flows/s over 300 s (it needed 573 s to finish 1.37 M flows). Even the load
  generator stayed below 5,000 flows/s over 300 s with four importers on this machine. Every flow was finally stored.
- **NFR02: NOT VERIFIED under the required load**, because 5,000 flows/s was not offered. Delay = age of the oldest flow the analysis has
  not yet processed, sampled every ≈ 1.5 s. It is an upper estimate of the publication → detection latency. At 4,348 flows/s it
  reached p95 132.6 s, far above 3 s. Under the higher required load it would not be smaller.
- The old synthetic port-scan latency probes are no longer used for NFR01/NFR02. Publication throughput is not
  reported as processing throughput.

## 9. Security (NFR06) and other campaign cases

| Case | Result |
|---|---|
| TC-027 authentication | PASS: 403 without or with invalid credentials, 200 with a session |
| TC-028 authorization | PASS: read-only API (405 for POST/PUT/DELETE), admin refuses non-staff |
| TC-029 validation / abuse | PASS: 400/404/413/414 without internals, throttling answers 429, secrets not exposed, ports on localhost |
| TC-031 operational logs | FAIL: the analysis does not log datasets or detections; consumers carry no dataset/ingestion id; analysis crash loop on `start_time` "broken" |
| TC-032 isolated environment | PASS |
| TC-037 invalid Kafka messages | FAIL (§5) |
| TC-004 feature formulas | FAIL: unique destination addresses and new-connection rate are not calculated (no implementation found) |
| TC-005 streaming | PASS |
| TC-006 window boundaries | FAIL: 21 / 41 / 81 ports spread over 1.001 / 10.01 / 60.06 s still raise a 1 / 10 / 60 s alert. Reproduced offline: detection is evaluated before the window rollover. |
| TC-007 / -008 / -009 / -010 | PASS (fixtures with serviceIp 127.1.1.1); SYN flood and distributed flood (configured service) not detected by rule, normal control raises 3 BRUTE_FORCE_LIKE |
| TC-013 / -014 / -035 | PASS |

Not re-run in Phase 2: TC-001–003, TC-015–020, TC-036, TC-024/-025 (resilience-extended), TC-026, TC-030, TC-033.
Their earlier results are in [TEST_CASE_RESULTS.md](TEST_CASE_RESULTS.md).

## 10. Failed tests

| Test | File | Reproduce | Expected | Actual | Component | Cause |
|---|---|---|---|---|---|---|
| scenario brute-https | scripts/system-test/scenario.py, scenarios.json | `source scripts/system-test/env.sh && .venv/bin/python scripts/system-test/scenario.py brute-https` | ≥ 1 BRUTE_FORCE_LIKE RULE between 203.178.143.112 and 184.0.48.150 | 0 | analysis | unsuitable input data for the current thresholds |
| scenario abnormal | same | `… scenario.py abnormal` | ≥ 1 ABNORMAL RULE in the surge | 0 RULE (21 STATISTICAL) | analysis | implementation: `shouldSendPatternAlerts` never True |
| TC-004 | scripts/system-test/functional.py | `scripts/system-test/run-campaign.sh test-results/campaign functional` | unique destinations and new-connection rate exposed | not calculated | analysis/backend | implementation (missing features, #22) |
| TC-006 | functional.py | same | no alert when the ports span more than W | alert in 1/10/60 s windows | analysis | implementation (window boundary) |
| TC-031 | scripts/system-test/security.py | `scripts/system-test/run-campaign.sh test-results/campaign security` | logs correlate modules; analysis survives an invalid flow | no dataset/detection logging; crash loop | analysis, backend | implementation |
| TC-037 | security.py | same | invalid messages rejected, not stored, no blocking | see §5 | backend consumers, analysis | implementation (validation disabled/absent) |
| DatasetIsolationTests | modules/analysis/Tests/known_defects/DatasetIsolationTests.py | `scripts/test-modules.sh known-defects` | identical detections isolated vs interleaved | differ | analysis | implementation (#9) |
| performance-formal | scripts/system-test/perf_pcap.py | `scripts/system-test/run-campaign.sh test-results/campaign performance` | ≥ 5,000 flows/s for 300 s in every stage | analysis 2,444 flows/s | analysis (and load generation) | implementation; the test machine could not offer 5,000 flows/s either |

## 11. Requirement coverage

VERIFIED: all mapped evidence passed. PARTIAL: some aspects verified, others failed or untested. NOT MET: a test failed.
NOT VERIFIED: no sufficient evidence. "Not re-run" verdicts come from the earlier campaign (4 December 2026).

| Req. | Verdict | Evidence (this phase unless stated) |
|---|---|---|
| F01 ingestion | VERIFIED (PCAP); invalid input not re-run | all scenarios; TC-001/-002 earlier |
| F02 flow extraction | PARTIAL | flow equivalence single vs split; TC-003 not re-run |
| F03 features | NOT MET | TC-004 |
| F04 stream processing | PARTIAL | TC-005 and scenarios pass; TC-037: invalid messages stored or block consumers |
| F05 windows | NOT MET | TC-006 |
| F06 rule-based | NOT MET | PORT_SCAN, DOS_LIKE pass; Brute HTTPS not detected (data); rule-based Abnormal disabled |
| F07 second method | VERIFIED (function) | statistical scenario, TC-011/-012/-034; low precision |
| F08 classification | VERIFIED | field checks, TC-013 (TC-036 not re-run) |
| F09 explainability | VERIFIED | field checks, TC-014, TC-035 |
| F10 database | NOT MET (not re-run) | configuration not stored (#23) |
| F11 REST API | PARTIAL | detections and windows retrieved in every scenario; no pagination; TC-016 not re-run |
| F12 dashboard | NOT VERIFIED in this phase | dashboard reachable for the demo; TC-017 not re-run |
| F13 filtering | PARTIAL | source/type filters used; TC-018 not re-run |
| F15 traceability | NOT MET | detection → window found, but windows without flows (#25), no link to the import (#24) |
| NFR01 throughput | **FAIL** | performance-formal |
| NFR02 latency | NOT VERIFIED (required load not offered; observed p95 132.6 s at 4,348 flows/s) | performance-formal |
| NFR03 scalability | VERIFIED | multi-importer |
| NFR04 resilience | NOT MET | recovery after a kill shown; poison messages stop processing (TC-031, TC-037) |
| NFR05 reproducible deployment | NOT VERIFIED | stacks rebuilt and started repeatedly; TC-026 not run |
| NFR06 security | PARTIAL | API: TC-027/-028/-029 pass; Kafka: no validation, no authentication |
| NFR07 testability | VERIFIED | module suites, campaign, CI |
| NFR08 observability | NOT MET | TC-031 |
| NFR09 isolation | VERIFIED | TC-032 |
| NFR10 documentation | NOT VERIFIED | documents updated, not reviewed by the team |

F14 (simulator) is withdrawn and not covered.

## 12. Outstanding prerequisites

- The shared location for the captures (not in Git, no Git LFS) has not been named.
- Provenance of the Slowloris and Brute HTTPS captures is not documented.
- A prepared real capture to replace the synthetic Abnormal fixture.
- Team decisions: minimum detection-quality figures; semantics of late/duplicate messages.
- The formal specification text, to confirm the requirement wording.
- A reference machine able to offer 5,000 flows/s for NFR01/NFR02.
