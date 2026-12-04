# Test case results

The checks behind every result, as recorded by the test scripts on 4 December 2026, after the rollback of PR #14 and #15. The
overview table is in [TEST_REPORT.md](TEST_REPORT.md). Results from before the rollback are in
[their own evidence folder](../evidence/final-2026-12-03/) and are not copied here.

Run a stage again with `scripts/system-test/run-campaign.sh <folder> functional` (or `quality`, `resilience`, `security`,
`performance`, `parallel`). Single tests: `scripts/system-test/functional.py <fixtures> <folder> TC-004`.

- **PASS:** every check is ok. **FAIL:** at least one is not.
- **BLOCKED:** the test could not be completed.

## What the rollback changed for each test

Every test was executed again. No result was taken over from the earlier campaign.

| Test | Now | Before | Effect of the rollback on this test |
|---|---|---|---|
| TC-001 Valid PCAP/flow input | **PASS** | PASS | Affected: Importer code changed |
| TC-002 Invalid import | **PASS** | PASS | Affected: Importer code changed |
| TC-003 Flow model coverage | **PASS** | PASS | Affected: Importer code changed |
| TC-004 Feature formulas | **FAIL** | FAIL | Affected: Analysis state and flow order changed |
| TC-005 Streaming integration | **PASS** | PASS | Affected: new Kafka key |
| TC-006 Window boundaries | **PASS** | PASS | Affected: Analysis state and flow order changed |
| TC-007 Port Scan | **PASS** | PASS | Affected: Analysis state and flow order changed |
| TC-008 DoS-like/flood | **FAIL** | FAIL | Affected: Analysis state and flow order changed |
| TC-009 Brute Force-like | **PASS** | FAIL | Affected: Analysis state and flow order changed |
| TC-010 Abnormal pattern | **PASS** | FAIL | Affected: Analysis state and flow order changed |
| TC-011 Second method | **PASS** | PASS | Affected: Analysis state and flow order changed |
| TC-012 Method comparison | **PASS** | PASS | Affected: Analysis state and flow order changed |
| TC-013 Detection schema | **PASS** | PASS | Affected: different detections |
| TC-014 Explainable alert | **PASS** | PASS | Affected: different detections |
| TC-015 Persistence and restart | **FAIL** | FAIL | Not affected, repeated as a quick check |
| TC-016 API endpoints | **PASS** | PASS | Not affected, repeated as a quick check |
| TC-017 Dashboard | **PASS** | PASS | Not affected, repeated as a quick check |
| TC-018 History filters | **PASS** | PASS | Not affected, repeated as a quick check |
| TC-019 Simulator modes | **FAIL** | FAIL | Not affected, repeated as a quick check |
| TC-020 End-to-end trace | **FAIL** | FAIL | Affected: importer publishes earlier |
| TC-021 Sustained throughput | **FAIL** | FAIL | Affected: new Kafka key, only one analysis instance |
| TC-022 p95 latency | **FAIL** | FAIL | Affected: new Kafka key, only one analysis instance |
| TC-023 Multiple instances | **PASS** | PASS | Affected: new Kafka key and shared state |
| TC-024 Single-instance failure | **PASS** | PASS | Affected: Analysis state and flow order changed |
| TC-025 Delayed/duplicate events | **FAIL** | FAIL | Affected: Analysis state and flow order changed |
| TC-026 Clean deployment | **BLOCKED** | BLOCKED | Not affected, repeated as a quick check |
| TC-027 Authentication | **FAIL** | FAIL | Not affected, repeated as a quick check |
| TC-028 Authorization | **FAIL** | FAIL | Not affected, repeated as a quick check |
| TC-029 Validation / API abuse | **FAIL** | FAIL | Not affected, repeated as a quick check |
| TC-030 Automated testability | **PASS** | FAIL | Affected: tests were moved |
| TC-031 Operational logs | **FAIL** | FAIL | Affected: the log line for datasets was reverted |
| TC-032 No production dependency | **PASS** | PASS | Not affected, repeated as a quick check |
| TC-033 Documentation completeness | **PASS** | PASS | Affected: the demonstration needs restarts of the analysis |
| TC-034 Quality evaluation | **PASS** | PASS | Affected: Analysis state and flow order changed |
| TC-035 Configurable thresholds | **PASS** | PASS | Affected: Analysis state and flow order changed |
| TC-036 Severity/confidence validity | **PASS** | PASS | Affected: different detections |

## TC-001 Valid PCAP/flow input: PASS

Commit `f4d97a9`, 2026-12-04 07:58 UTC, 36 s. [functional.json](../evidence/post-rollback-2026-12-04/functional.json)

- ok: known-packets.pcap: exit 0, COMPLETED, 4 flows (expected 4)
- ok: known-packets.pcap: Kafka +4, database +4
- ok: known-packets.pcap: report carries the input SHA-256
- ok: ds06-valid.csv: exit 0, COMPLETED, 20 flows (expected 20)
- ok: ds06-valid.csv: Kafka +20, database +20
- ok: ds06-valid.csv: report carries the input SHA-256
- ok: normal.jsonl: exit 0, COMPLETED, 3428 flows (expected 3428)
- ok: normal.jsonl: Kafka +3428, database +3428
- ok: normal.jsonl: report carries the input SHA-256
- ok: synscan.pcapng (public sample): 2002 flows

## TC-002 Invalid import: PASS

Commit `f4d97a9`, 2026-12-04 07:59 UTC, 29 s. [functional.json](../evidence/post-rollback-2026-12-04/functional.json)

- ok: ds06-corrupt.pcap as pcap: exit 1, UNSUPPORTED_FILE_FORMAT: not a pcap/pcapng capture (magic bytes 74686973); nothing published
- ok: ds06-empty.jsonl as flows: exit 1, FILE_EMPTY: input file is empty; nothing published
- ok: ds06-unsupported.xlsx as flows: exit 1, UNSUPPORTED_FILE_FORMAT: cannot infer dataset format from extension '.xlsx'; use --format csv|jsonl; nothing published
- ok: ds06-unsupported.xlsx as pcap: exit 1, UNSUPPORTED_FILE_FORMAT: not a pcap/pcapng capture (magic bytes 504b0304); nothing published
- ok: ds06-bad-header.csv as flows: exit 1, INVALID_DATASET_HEADER: dataset header lacks required columns ['bytes', 'dst_ip', 'dst_port', 'duration_ms', 'pack; nothing published
- ok: does-not-exist.pcap as pcap: exit 1, FILE_NOT_FOUND: input file does not exist: /data/systest/does-not-exist.pcap; nothing published
- ok: 10 valid + 8 invalid records: {'read': 18, 'accepted': 10, 'rejected': 8}, codes {'INVALID_COUNTER': 1, 'INVALID_DURATION': 1, 'INVALID_IP_ADDRESS': 1, 'INVALID_PORT': 1, 'INVALID_PROTOCOL': 1, 'INVALID_TIMESTAMP': 1, 'MALFORMED_RECORD': 1, 'MISSING_REQUIRED_FIELD': 1}, Kafka +10, database +10
- ok: truncated capture: COMPLETED_WITH_REJECTIONS, warning 'capture incomplete (TRUNCATED_CAPTURE at byte 562); flows describe only the 6 pa'
- Note: a partly rejected import exits 0 (COMPLETED_WITH_REJECTIONS) unless --fail-on-rejections is given

## TC-003 Flow model coverage: PASS

Commit `f4d97a9`, 2026-12-04 07:59 UTC, 16 s. [functional.json](../evidence/post-rollback-2026-12-04/functional.json)

- ok: TCP 10.20.0.5:443 -> 10.10.0.10:40000: expected (0.0, 1, 40, 18) (ms, packets, bytes, flags), got [(0.0, 1, 40, 18)]
- ok: UDP 10.10.0.10:40001 -> 10.10.0.2:53: expected (0.0, 1, 58, None) (ms, packets, bytes, flags), got [(0.0, 1, 58, None)]
- ok: ICMP 10.10.0.10:None -> 10.20.0.5:None: expected (0.0, 1, 52, None) (ms, packets, bytes, flags), got [(0.0, 1, 52, None)]
- ok: TCP 10.10.0.10:40000 -> 10.20.0.5:443: expected (250.0, 4, 260, 27) (ms, packets, bytes, flags), got [(250.0, 4, 260, 27)]
- ok: all fields identical in PostgreSQL
- ok: missing optional TCP flags are accepted and stored as NULL, not 0

## TC-004 Feature formulas: FAIL

Commit `f4d97a9`, 2026-12-04 07:59 UTC, 22 s. [functional.json](../evidence/post-rollback-2026-12-04/functional.json)

- ok: unique destination ports: reported [{'name': 'Ports Scanned', 'value': 11}], reference 11
- ok: total_network_flows: API 11, reference 11
- ok: packets_per_second: API 22.0, reference 22.0
- ok: bytes_per_second: API 2200.0, reference 2200.0
- ok: active_connections: API 11, reference 11
- **FAIL**: unique destination addresses calculated and exposed
- **FAIL**: new-connection rate calculated and exposed
- Note: statistics are read with the detection consumer held back until all flows were stored (formula test without the race, see TC-020)
- Note: source search for both missing features: no implementation found

## TC-005 Streaming integration: PASS

Commit `f4d97a9`, 2026-12-04 08:00 UTC, 41 s. [functional.json](../evidence/post-rollback-2026-12-04/functional.json)

- ok: detections published during the stream ([1, 5, 9, 13, 17] at seconds 1,5,9,...)
- ok: consumer lag stays bounded while streaming (max 0)
- ok: flows Kafka 240 = database 240; detections Kafka 20 = database 20

## TC-006 Window boundaries: PASS

Commit `f4d97a9`, 2026-12-04 08:01 UTC, 36 s. [functional.json](../evidence/post-rollback-2026-12-04/functional.json)

- ok: 11 ports in exactly 1 s: windows [1], expected [1]
- ok: 11 ports in 1.001 s: windows [], expected []
- ok: 21 ports in exactly 10 s: windows [10], expected [10]
- ok: 21 ports in 10.01 s: windows [], expected []
- ok: 51 ports in exactly 60 s: windows [60], expected [60]
- ok: 51 ports in 60.06 s: windows [], expected []
- ok: 10 ports in 0.5 s (threshold not exceeded): windows [], expected []
- ok: 51 ports in 0.9 s: windows [1, 10, 60], expected [1, 10, 60]
- Note: ANALYSIS-005 reproduced: 30 s long flows end (and are windowed) at 00:00:30-00:00:31, the detection reports a window ending 00:00:01

## TC-007 Port Scan: PASS

Commit `f4d97a9`, 2026-12-04 08:01 UTC, 52 s. [functional.json](../evidence/post-rollback-2026-12-04/functional.json)

- ok: port-scan (monitored service 127.1.1.1): 34 matching PORT_SCAN detections {'RULE': 29, 'STATISTICAL': 5}
- ok: normal control, PORT_SCAN: 0 detections {}
- Note: detected by rule: port-scan (monitored service 10.20.0.5): 25 matching PORT_SCAN detections {'RULE': 23, 'STATISTICAL': 2}
- Note: normal control with the service at another address: 218 PORT_SCAN detections

## TC-008 DoS-like/flood: FAIL

Commit `f4d97a9`, 2026-12-04 08:02 UTC, 160 s. [functional.json](../evidence/post-rollback-2026-12-04/functional.json)

- ok: dos-http-flood (monitored service 127.1.1.1): 40 matching DOS_LIKE detections {'RULE': 32, 'STATISTICAL': 8}
- ok: dos-held-open (monitored service 127.1.1.1): 15 matching DOS_LIKE detections {'RULE': 15}
- **FAIL**: normal control, DOS_LIKE: 3 detections {('DoS_Hulk', 'STATISTICAL'): 3}
- Note: detected by rule: dos-http-flood (monitored service 10.20.0.5): 105 matching DOS_LIKE detections {'RULE': 101, 'STATISTICAL': 4}
- Note: detected by rule: dos-held-open (monitored service 10.20.0.5): 19 matching DOS_LIKE detections {'RULE': 17, 'STATISTICAL': 2}
- Note: NOT detected by rule: dos-syn-flood (monitored service 127.1.1.1): 0 matching DOS_LIKE detections {}
- Note: NOT detected by rule: dos-syn-flood (monitored service 10.20.0.5): 0 matching DOS_LIKE detections {}
- Note: NOT detected by rule: dos-distributed (monitored service 127.1.1.1): 415 matching DOS_LIKE detections {'STATISTICAL': 415}
- Note: detected by rule: dos-distributed (monitored service 10.20.0.5): 108 matching DOS_LIKE detections {'RULE': 60, 'STATISTICAL': 48}
- Note: normal control with the service at another address: 50 DOS_LIKE detections

## TC-009 Brute Force-like: PASS

Commit `f4d97a9`, 2026-12-04 08:05 UTC, 45 s. [functional.json](../evidence/post-rollback-2026-12-04/functional.json)

- ok: brute-force (monitored service 127.1.1.1): 81 matching BRUTE_FORCE_LIKE detections {'RULE': 69, 'STATISTICAL': 12}
- Note: NOT detected by rule: brute-force (monitored service 10.20.0.5): 0 matching BRUTE_FORCE_LIKE detections {}
- Note: FALSE POSITIVES, normal control, BRUTE_FORCE_LIKE: 88 detections {('BRUTE_FORCE_LIKE', 'RULE'): 88}
- Note: normal control with the service at another address: 0 BRUTE_FORCE_LIKE detections

## TC-010 Abnormal pattern: PASS

Commit `f4d97a9`, 2026-12-04 08:05 UTC, 59 s. [functional.json](../evidence/post-rollback-2026-12-04/functional.json)

- ok: abnormal-surge: 18 matching detections {('Abnormal_Connection_Heavy_Traffic', 'STATISTICAL'): 12, ('Abnormal_Connection_Big_Payloads', 'STATISTICAL'): 6}
- ok: abnormal-transfer: 41 matching detections {('Abnormal_Connection_Big_Payloads', 'RULE'): 39, ('Abnormal_Connection_Big_Payloads', 'STATISTICAL'): 2}
- Note: abnormal-fan-out: 2 matching detections {('Abnormal_Connection_Big_Payloads', 'STATISTICAL'): 1, ('Abnormal_Connection_Heavy_Traffic', 'STATISTICAL'): 1}
- Note: of these, 39 come from the rule-based detector (default rules: > 2,500 flows/s or > 1 GB per 10 s)
- Note: FALSE POSITIVES, normal control, ABNORMAL_CONNECTION_PATTERN: 6 detections {('Abnormal_Connection_Big_Payloads', 'STATISTICAL'): 6}

## TC-011 Second method: PASS

Commit `f4d97a9`, 2026-12-04 08:46 UTC, 2 s. [quality.json](../evidence/post-rollback-2026-12-04/quality.json)

- ok: z-score method raises its own detections (method STATISTICAL) for labelled anomalies: 12 of 16 episodes
- ok: it decides independently of the rules: 3 episodes found only by it (internal fan-out, 20x connection surge, HTTP flood, 200 sources)
- Note: decisions carry severity and confidence derived from the z-score; the z-score itself is not published

## TC-012 Method comparison: PASS

Commit `f4d97a9`, 2026-12-04 08:46 UTC, 2 s. [quality.json](../evidence/post-rollback-2026-12-04/quality.json)

- ok: both methods judged on the same 40 blocks x 4 types ([160, 160])
- Note: PORT_SCAN: rules F1=1.0 (TP 4 FP 0 FN 0), statistical F1=0.667 (TP 4 FP 4 FN 0)
- Note: DOS_LIKE: rules F1=0.571 (TP 2 FP 1 FN 2), statistical F1=0.098 (TP 2 FP 35 FN 2)
- Note: BRUTE_FORCE_LIKE: rules F1=0.182 (TP 4 FP 36 FN 0), statistical F1=0.146 (TP 3 FP 34 FN 1)
- Note: ABNORMAL_CONNECTION_PATTERN: rules F1=0.333 (TP 1 FP 1 FN 3), statistical F1=0.158 (TP 3 FP 31 FN 1)

## TC-013 Detection schema: PASS

Commit `f4d97a9`, 2026-12-04 08:06 UTC, 2 s. [functional.json](../evidence/post-rollback-2026-12-04/functional.json)

- ok: 5562 stored detections, all of id, detected_at_us, type, severity, confidence, source_ip, destination_ip, window, method, rule_id present (0 incomplete)
- ok: detection IDs unique
- ok: types ['ABNORMAL_CONNECTION_PATTERN', 'BRUTE_FORCE_LIKE', 'DOS_LIKE', 'PORT_SCAN']
- ok: confidence within [0,1]
- Note: the ID is assigned by the database; the Kafka DetectionEvent has none

## TC-014 Explainable alert: PASS

Commit `f4d97a9`, 2026-12-04 08:06 UTC, 2 s. [functional.json](../evidence/post-rollback-2026-12-04/functional.json)

- ok: 5562 detections carry an explanation and feature values
- ok: value is the measured feature behind the rule (> 10 ports/1 s): {'name': 'Ports Scanned', 'value': 49}
- Note: example: 'Multiple ports were checked by a single user, potentially in an attempt to find vurnabilities'; threshold and z-score are not part of the evidence, one feature per detection

## TC-015 Persistence and restart: FAIL

Commit `f4d97a9`, 2026-12-04 08:06 UTC, 20 s. [functional.json](../evidence/post-rollback-2026-12-04/functional.json)

- ok: flows/detections/windows identical after restarting database and backend: (143618, 5562, 5562)
- ok: new data is persisted after the restart
- **FAIL**: detection configuration persisted; tables: core_detection, core_networkflow, core_timewindow, core_windowflow

## TC-016 API endpoints: PASS

Commit `f4d97a9`, 2026-12-04 08:07 UTC, 8 s. [functional.json](../evidence/post-rollback-2026-12-04/functional.json)

- ok: GET /health/: 200,  records, 0.0 MB
- ok: GET /flows/: 200, 143630 records, 54.7 MB
- ok: GET /windows/: 200, 5563 records, 0.6 MB
- ok: GET /detections/: 200, 5563 records, 2.3 MB
- ok: GET /detections/5562/: 200
- ok: GET /detections/5562/window/: 200
- ok: GET /windows/5562/: 200
- ok: GET /windows/5562/statistics/: 200
- ok: GET /windows/5562/flows/: 200
- ok: GET /windows/5562/detection/: 200
- ok: GET /flows/143630/: 200
- ok: unknown id: 404
- Note: statistics exist per stored detection window only; there is no endpoint for current or overall traffic statistics
- Note: no pagination and no flow filters: /flows/ always returns the whole table

## TC-017 Dashboard: PASS

Commit `f4d97a9`, 2026-12-04 08:07 UTC, 52 s. [functional.json](../evidence/post-rollback-2026-12-04/functional.json)

- ok: overview shows 5563 detections and 143630 flows (= database)
- ok: overview shows the severity distribution {'MEDIUM': '1336', 'CRITICAL': '1323', 'LOW': '2904'}
- ok: overview renders two charts
- ok: detection list shows the database count
- ok: detail of #101 shows type, severity, source, explanation and feature value 11
- ok: traffic explorer shows the database flow count
- ok: time window page renders
- ok: new detections appear on the open page without reload (5563 -> 5564, 30 s polling)
- ok: no JavaScript errors []

## TC-018 History filters: PASS

Commit `f4d97a9`, 2026-12-04 08:08 UTC, 6 s. [functional.json](../evidence/post-rollback-2026-12-04/functional.json)

- ok: API ?type=PORT_SCAN: 2058 of 5564 records, reference 2058
- ok: API ?severity=LOW: 2905 of 5564 records, reference 2905
- ok: API ?source_ip=127.1.1.1: 1545 of 5564 records, reference 1545
- ok: API ?start_timestamp_us=2026-12-04T08%3A03%3A01.963000Z&end_timestamp_us=2026-12-04T08%3A04%3A2: 1393 of 5564 records, reference 1393
- ok: API ?type=BRUTE_FORCE_LIKE&severity=LOW&start_timestamp_us=2026-12-04T08%3A03%3A01.963000Z: 644 of 5564 records, reference 644
- ok: API ?severity=NONE: 0 of 5564 records, reference 0
- ok: history page filter (severity MEDIUM, type PORT_SCAN): 620 records, reference 620
- ok: the rendered table holds only matching rows

## TC-019 Simulator modes: FAIL

Commit `f4d97a9`, 2026-12-04 08:08 UTC, 2 s. [functional.json](../evidence/post-rollback-2026-12-04/functional.json)

- **FAIL**: modules/traffic-simulator contains an implementation (0 files besides .gitkeep)
- **FAIL**: Compose defines a simulator service
- Note: the simulator is excluded from this campaign by the project owner; scripts/system-test/fixtures.py is test data, not a simulator

## TC-020 End-to-end trace: FAIL

Commit `f4d97a9`, 2026-12-04 08:08 UTC, 44 s. [functional.json](../evidence/post-rollback-2026-12-04/functional.json)

- ok: input -> Kafka: 4644 flows carry a unique netguard-flow-id header
- **FAIL**: a correlation identifier is stored with flows or detections (columns: byte_count, confidence, destination_ip, destination_port, detected_at_us, duration_us, explanation, id, key_feature_values, method, packet_count, protocol, rule_id, severity, source_ip, source_port, start_timestamp_us, tcp_flags, type, window_id)
- **FAIL**: detections name their dataset or triggering flow (fields: type, method, rule_id, severity, confidence, src_ip, dst_ip, timestamp, window_start, duration_seconds, features, explanation)
- **FAIL**: triggering flow linked to its detection through /windows/<id>/flows/: 21 of 29 (0 detections have no linked flow at all)
- Note: same import with the detection consumer held back until all flows were stored: 27 of 32 linked, 0 without any flow (the difference is the race between the two backend consumers)

## TC-021 Sustained throughput: FAIL

Commit `01e3b05`. 5,101 flows/s offered for 305 s. Analysis 2,248/s, flow storage 4,082/s, detection storage 19 of 1,183/s. [performance-run1.json](../evidence/post-rollback-2026-12-04/performance-run1.json)

One analysis and six flow consumer instances. Stopped after the first valid run on mains power, because the failure is conclusive.

## TC-022 p95 latency: FAIL

Commit `01e3b05`. No detection within 3 s at 5,000 flows/s: median 38 s, 905 of 2,480 scans without a detection one minute after the load. [performance-run1.json](../evidence/post-rollback-2026-12-04/performance-run1.json)

At the importer's own speed (1,808 flows/s) it is 0.022 s from Kafka. That rate is too low to count.

## TC-023 Multiple instances: PASS

Commit `f4d97a9`. Ran in parallel for 24.6 s, 47,080 flows and 22,599 detections complete at every stage. [parallel-importers.txt](../evidence/post-rollback-2026-12-04/parallel-importers.txt)

The requirement is met by two importers. Their detections influence each other.

## TC-024 Single-instance failure: PASS

Commit `f4d97a9`, 2026-12-04 08:47 UTC, 680 s. [resilience.json](../evidence/post-rollback-2026-12-04/resilience.json)

- ok: importer A killed during start (exit 137, 0 of 148302 flows published): importer B completed 148302 of 148302
- ok: every published flow was stored exactly once: 148302 = 0 + 148302
- ok: importer A killed during publication (exit 137, 10583 of 148302 flows published): importer B completed 148302 of 148302
- ok: every published flow was stored exactly once: 158885 = 10583 + 148302
- ok: analysis crashed under load: running again True (restarts 1), detection working at the end of the load True, all consumers caught up True, longest detection delay 46.6 s
- ok: analysis crash: API stayed available
- ok: backend-flow-consumer crashed under load: running again True (restarts 1), detection working at the end of the load True, all consumers caught up True, longest detection delay 0.0 s
- ok: backend-flow-consumer crash: API stayed available
- Note: flow storage caught up after the start test: True, analysis: True
- Note: flow storage caught up after the publication test: True, analysis: True
- Note: re-running the killed import publishes everything again: 148302 flows, of which 10583 are now stored twice (no resume, no de-duplication)
- Note: analysis crash reconciliation: 69996 flows accepted, 69996 stored; 0 of 552 probes lost their detection, 0 detected twice
- Note: backend-flow-consumer crash reconciliation: 69996 flows accepted, 70015 stored; 0 of 552 probes lost their detection, 0 detected twice

## TC-025 Delayed/duplicate events: FAIL

Commit `c91907d`, 2026-12-04 09:23 UTC, 91 s. [resilience.json](../evidence/post-rollback-2026-12-04/resilience.json)

- **FAIL**: duplicated messages do not change the alerts: 4 events -> 0 alerts, the same 4 events delivered twice -> 2 alerts [{'name': 'Failed connections amount', 'value': 8}]
- **FAIL**: duplicated messages are stored once: 8 rows for 4 distinct events
- **FAIL**: delayed events give the same alerts: {'in order': [(1, 'LOW')], 'second half delayed': []}
- **FAIL**: same data under a new dataset id: identical alerts (171 and 62, issue #9)
- **FAIL**: re-import with the same dataset id gives identical alerts: 171 first, 69 second, 218 differ (issue #12)
- Note: control, same data after a restart of the analysis: different alerts (171 and 167; differences without a restart in between are possible because the order across partitions is not fixed, issue #11)
- Note: semantics for late, duplicate and replayed messages were never agreed (Test Plan appendix B); the criterion used is section 8.4: replay must not silently corrupt alerts

## TC-026 Clean deployment: BLOCKED

Commit `8f4224f`. A fresh clone was deployed with the documented commands (29 s, images already cached) and processed all demonstration files. No independent person has repeated it. [clean-deployment.txt](../evidence/post-rollback-2026-12-04/clean-deployment.txt)

Needs a team member who did not write the procedure.

## TC-027 Authentication: FAIL

Commit `f4d97a9`, 2026-12-04 09:02 UTC, 2 s. [security.json](../evidence/post-rollback-2026-12-04/security.json)

- **FAIL**: no credentials: {'/flows/': 200, '/windows/': 200, '/detections/': 200} (expected 401/403)
- **FAIL**: invalid bearer token: {'/flows/': 200, '/windows/': 200, '/detections/': 200} (expected 401/403)
- **FAIL**: invalid basic credentials: {'/flows/': 200, '/windows/': 200, '/detections/': 200} (expected 401/403)
- Note: no authentication classes are configured (backend/config/settings.py) and no view requires a login

## TC-028 Authorization: FAIL

Commit `f4d97a9`, 2026-12-04 09:02 UTC, 5 s. [security.json](../evidence/post-rollback-2026-12-04/security.json)

- **FAIL**: administrative API operations with role-based authorization exist (0 permission checks in the backend)
- Note: the API is read-only: {'POST': 403, 'PUT': 403, 'DELETE': 403}; it offers no administrative operation (configuration, import, deletion)
- Note: Django admin (port 8000, not proxied by the frontend): a non-staff account is refused; anonymous users are redirected to the login page

## TC-029 Validation / API abuse: FAIL

Commit `f4d97a9`, 2026-12-04 09:02 UTC, 4 s. [security.json](../evidence/post-rollback-2026-12-04/security.json)

- ok: invalid timestamp: 400 (expected 400/404 without internals)
- **FAIL**: invalid source address: 500, response exposes debug details (expected 400/404 without internals)
- **FAIL**: unknown severity: 200 (expected 400/404 without internals)
- **FAIL**: NUL character: 500, response exposes debug details (expected 400/404 without internals)
- ok: id out of range: 404 (expected 400/404 without internals)
- ok: non-numeric id: 404 (expected 400/404 without internals)
- ok: 3 MB request body: 413
- ok: 20 kB query string: 414
- **FAIL**: 300 requests in 0.6 s: status codes [200] (expected throttling, 429)
- ok: no .env file tracked, and the configured secrets appear neither in the repository nor in container logs
- ok: published ports are bound to localhost only: ['127.0.0.1:28000', '127.0.0.1:23000', '127.0.0.1:29094']; PostgreSQL is not published
- Note: one unauthenticated GET /flows/ returns the complete table (0 rows, 0.0 MB): an amplification risk without pagination

## TC-030 Automated testability: PASS

Commit `f4d97a9`. All suites run with one command and give the same result every time. [module-suites.txt](../evidence/post-rollback-2026-12-04/module-suites.txt)

The plan asks whether the suites run reproducibly. The analysis suite does, but 39 tests fail and 1 has an error. Its CI jobs stay red. Counted as failed before.

## TC-031 Operational logs: FAIL

Commit `f4d97a9`, 2026-12-04 09:02 UTC, 51 s. [security.json](../evidence/post-rollback-2026-12-04/security.json)

- ok: importer logs start, finish and ingestion id
- ok: importer reports every rejected record with a reason code (8)
- ok: flow consumer logs persisted batches
- **FAIL**: analysis logs the dataset it works on
- ok: detection consumer logs each stored detection
- **FAIL**: analysis logs the creation of a detection
- **FAIL**: backend consumer logs carry the dataset or ingestion id, so a flow can be followed across modules
- ok: flow consumer reports an invalid message with topic, partition and offset
- ok: a database outage is logged by the flow consumer
- ok: flows received during the outage are stored afterwards: 9 of 9
- ok: start-up events are logged
- Note: the analysis service crashed and restarted 1 times during this test: ["ValueError: Invalid isoformat string: 'broken'"]

## TC-032 No production dependency: PASS

Commit `f4d97a9`, 2026-12-04 09:03 UTC, 125 s. [security.json](../evidence/post-rollback-2026-12-04/security.json)

- ok: containers have no route to external networks
- ok: port-scan: import exit 0, 4644 flows delivered, +4644 flows and +153 detections stored
- ok: dos-http-flood: import exit 0, 15491 flows delivered, +15491 flows and +102 detections stored
- ok: brute-force: import exit 0, 3997 flows delivered, +3997 flows and +55 detections stored
- ok: abnormal-surge: import exit 0, 14267 flows delivered, +14267 flows and +533 detections stored
- ok: API answers through the frontend on the isolated network
- Note: external access is needed only to build images and download public sample captures

## TC-033 Documentation completeness: PASS

Commit `8f4224f`. Start, demonstration, Kafka check, module and system tests executed as documented; outdated parts corrected first. [clean-deployment.txt](../evidence/post-rollback-2026-12-04/clean-deployment.txt)

## TC-034 Quality evaluation: PASS

Commit `f4d97a9`, 2026-12-04 08:25 UTC, 1287 s. [quality.json](../evidence/post-rollback-2026-12-04/quality.json)

- ok: quality-evaluation: all metrics computed for both methods
- ok: quality-evaluation-other-service: all metrics computed for both methods
- Note: quality-evaluation: 5536 detections
- Note: quality-evaluation-other-service: 9404 detections
- Note: numerical acceptance thresholds were never set by the team (Test Plan section 8.3): acceptance of these values is a pending team decision

## TC-035 Configurable thresholds: PASS

Commit `f4d97a9`, 2026-12-04 08:09 UTC, 423 s. [functional.json](../evidence/post-rollback-2026-12-04/functional.json)

- ok: default threshold 10: 8 ports no detection, 15 ports detection
- ok: threshold changed to 5: 8 ports detected, first alert at [6] ports (expected 6)
- ok: default restored: 8 ports no detection
- Note: thresholds are Python constants (modules/analysis/Scripts/Config.py): changing them needs a rebuilt image or a mounted file plus a restart

## TC-036 Severity/confidence validity: PASS

Commit `f4d97a9`, 2026-12-04 08:16 UTC, 3 s. [functional.json](../evidence/post-rollback-2026-12-04/functional.json)

- ok: severities {'LOW': 2986, 'MEDIUM': 1379, 'CRITICAL': 1371}
- ok: confidence in [0,1]: min 0.0, max 1.0
- ok: all 5736 severity/confidence pairs identical in the API
- Note: HIGH is never produced: FlowHandler.JudgeSeverity returns only LOW, MEDIUM or CRITICAL
