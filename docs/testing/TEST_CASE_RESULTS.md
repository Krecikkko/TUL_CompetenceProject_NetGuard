# Test case results

The checks behind every result, as recorded by the test scripts. The overview table is in [TEST_REPORT.md](TEST_REPORT.md).

Run a stage again with `scripts/system-test/run-campaign.sh <folder> functional` (or `quality`, `resilience`, `security`,
`performance`, `parallel`). Single tests: `scripts/system-test/functional.py <fixtures> <folder> TC-004`.

- **PASS:** every check is ok. **FAIL:** at least one is not.
- **BLOCKED:** the test could not be completed.

## TC-001 Valid PCAP/flow input: PASS

Commit `fd03ddd`, 2026-12-03 21:35 UTC, 33 s. [functional.json](../evidence/final-2026-12-03/functional.json)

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

Commit `fd03ddd`, 2026-12-03 21:35 UTC, 21 s. [functional.json](../evidence/final-2026-12-03/functional.json)

- ok: ds06-corrupt.pcap as pcap: exit 1, UNSUPPORTED_FILE_FORMAT: not a pcap/pcapng capture (magic bytes 74686973); nothing published
- ok: ds06-empty.jsonl as flows: exit 1, FILE_EMPTY: input file is empty; nothing published
- ok: ds06-unsupported.xlsx as flows: exit 1, UNSUPPORTED_FILE_FORMAT: cannot infer dataset format from extension '.xlsx'; use --format csv/jsonl; nothing published
- ok: ds06-unsupported.xlsx as pcap: exit 1, UNSUPPORTED_FILE_FORMAT: not a pcap/pcapng capture (magic bytes 504b0304); nothing published
- ok: ds06-bad-header.csv as flows: exit 1, INVALID_DATASET_HEADER: dataset header lacks required columns ['bytes', 'dst_ip', 'dst_port', 'duration_ms', 'pack; nothing published
- ok: does-not-exist.pcap as pcap: exit 1, FILE_NOT_FOUND: input file does not exist: /data/systest/does-not-exist.pcap; nothing published
- ok: 10 valid + 8 invalid records: {'read': 18, 'accepted': 10, 'rejected': 8}, codes {'INVALID_COUNTER': 1, 'INVALID_DURATION': 1, 'INVALID_IP_ADDRESS': 1, 'INVALID_PORT': 1, 'INVALID_PROTOCOL': 1, 'INVALID_TIMESTAMP': 1, 'MALFORMED_RECORD': 1, 'MISSING_REQUIRED_FIELD': 1}, Kafka +10, database +10
- ok: truncated capture: COMPLETED_WITH_REJECTIONS, warning 'capture incomplete (TRUNCATED_CAPTURE at byte 562); flows describe only the 6 pa'
- Note: a partly rejected import exits 0 (COMPLETED_WITH_REJECTIONS) unless --fail-on-rejections is given

## TC-003 Flow model coverage: PASS

Commit `fd03ddd`, 2026-12-03 21:36 UTC, 13 s. [functional.json](../evidence/final-2026-12-03/functional.json)

- ok: TCP 10.20.0.5:443 -> 10.10.0.10:40000: expected (0.0, 1, 40, 18) (ms, packets, bytes, flags), got [(0.0, 1, 40, 18)]
- ok: UDP 10.10.0.10:40001 -> 10.10.0.2:53: expected (0.0, 1, 58, None) (ms, packets, bytes, flags), got [(0.0, 1, 58, None)]
- ok: ICMP 10.10.0.10:None -> 10.20.0.5:None: expected (0.0, 1, 52, None) (ms, packets, bytes, flags), got [(0.0, 1, 52, None)]
- ok: TCP 10.10.0.10:40000 -> 10.20.0.5:443: expected (250.0, 4, 260, 27) (ms, packets, bytes, flags), got [(250.0, 4, 260, 27)]
- ok: all fields identical in PostgreSQL
- ok: missing optional TCP flags are accepted and stored as NULL, not 0

## TC-004 Feature formulas: FAIL

Commit `fd03ddd`, 2026-12-03 21:36 UTC, 19 s. [functional.json](../evidence/final-2026-12-03/functional.json)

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

Commit `fd03ddd`, 2026-12-03 21:36 UTC, 666 s. [functional.json](../evidence/final-2026-12-03/functional.json)

- ok: detections published during the stream ([1, 5, 9, 13, 17] at seconds 1,5,9,...)
- ok: consumer lag stays bounded while streaming (max 0)
- ok: flows Kafka 240 = database 240; detections Kafka 20 = database 20

## TC-006 Window boundaries: PASS

Commit `fd03ddd`, 2026-12-03 21:47 UTC, 18 s. [functional.json](../evidence/final-2026-12-03/functional.json)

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

Commit `fd03ddd`, 2026-12-03 21:48 UTC, 41 s. [functional.json](../evidence/final-2026-12-03/functional.json)

- ok: port-scan (monitored service 127.1.1.1): 41 matching PORT_SCAN detections {'RULE': 35, 'STATISTICAL': 6}
- ok: normal control: 0 PORT_SCAN detections {}
- Note: detected by rule: port-scan (monitored service 10.20.0.5): 29 matching PORT_SCAN detections {'RULE': 26, 'STATISTICAL': 3}
- Note: normal control with the service at another address: 189 PORT_SCAN detections

## TC-008 DoS-like/flood: FAIL

Commit `fd03ddd`, 2026-12-03 21:48 UTC, 142 s. [functional.json](../evidence/final-2026-12-03/functional.json)

- ok: dos-http-flood (monitored service 127.1.1.1): 32 matching DOS_LIKE detections {'STATISTICAL': 5, 'RULE': 27}
- ok: dos-held-open (monitored service 127.1.1.1): 9 matching DOS_LIKE detections {'RULE': 9}
- **FAIL**: normal control: 1 DOS_LIKE detections {'STATISTICAL': 1}
- Note: detected by rule: dos-http-flood (monitored service 10.20.0.5): 90 matching DOS_LIKE detections {'STATISTICAL': 4, 'RULE': 86}
- Note: detected by rule: dos-held-open (monitored service 10.20.0.5): 17 matching DOS_LIKE detections {'RULE': 16, 'STATISTICAL': 1}
- Note: NOT detected by rule: dos-syn-flood (monitored service 127.1.1.1): 0 matching DOS_LIKE detections {}
- Note: NOT detected by rule: dos-syn-flood (monitored service 10.20.0.5): 0 matching DOS_LIKE detections {}
- Note: NOT detected by rule: dos-distributed (monitored service 127.1.1.1): 2903 matching DOS_LIKE detections {'STATISTICAL': 2903}
- Note: detected by rule: dos-distributed (monitored service 10.20.0.5): 97 matching DOS_LIKE detections {'RULE': 43, 'STATISTICAL': 54}
- Note: normal control with the service at another address: 56 DOS_LIKE detections

## TC-009 Brute Force-like: FAIL

Commit `fd03ddd`, 2026-12-03 21:51 UTC, 32 s. [functional.json](../evidence/final-2026-12-03/functional.json)

- ok: brute-force (monitored service 127.1.1.1): 89 matching BRUTE_FORCE_LIKE detections {'RULE': 77, 'STATISTICAL': 12}
- **FAIL**: normal control: 96 BRUTE_FORCE_LIKE detections {'RULE': 94, 'STATISTICAL': 2}
- Note: NOT detected by rule: brute-force (monitored service 10.20.0.5): 0 matching BRUTE_FORCE_LIKE detections {}
- Note: normal control with the service at another address: 0 BRUTE_FORCE_LIKE detections

## TC-010 Abnormal pattern: FAIL

Commit `fd03ddd`, 2026-12-03 21:51 UTC, 65 s. [functional.json](../evidence/final-2026-12-03/functional.json)

- ok: abnormal-surge: 10 matching detections {('Abnormal_Connection_Heavy_Traffic', 'STATISTICAL'): 10}
- ok: abnormal-transfer: 61 matching detections {('Abnormal_Connection_Big_Payloads', 'RULE'): 61}
- **FAIL**: normal control: 7 ABNORMAL_CONNECTION_PATTERN detections {('Abnormal_Connection_Big_Payloads', 'STATISTICAL', 1): 7}
- Note: abnormal-fan-out: 1 matching detections {('Abnormal_Connection_Heavy_Traffic', 'STATISTICAL'): 1}
- Note: of these, 61 come from the rule-based detector (default rules: > 2,500 flows/s or > 1 GB per 10 s)

## TC-011 Second method: PASS

Commit `3911748`, 2026-12-03 22:58 UTC, 0 s. [quality.json](../evidence/final-2026-12-03/quality.json)

- ok: z-score method raises its own detections (method STATISTICAL) for labelled anomalies: 13 of 16 episodes
- ok: it decides independently of the rules: 4 episodes found only by it (internal fan-out, 20x connection surge, HTTP flood, 200 sources, 5x connection surge)
- Note: decisions carry severity and confidence derived from the z-score; the z-score itself is not published

## TC-012 Method comparison: PASS

Commit `3911748`, 2026-12-03 22:58 UTC, 0 s. [quality.json](../evidence/final-2026-12-03/quality.json)

- ok: both methods judged on the same 40 blocks x 4 types ([160, 160])
- Note: PORT_SCAN: rules F1=1.0 (TP 4 FP 0 FN 0), statistical F1=0.667 (TP 4 FP 4 FN 0)
- Note: DOS_LIKE: rules F1=0.571 (TP 2 FP 1 FN 2), statistical F1=0.103 (TP 2 FP 33 FN 2)
- Note: BRUTE_FORCE_LIKE: rules F1=0.182 (TP 4 FP 36 FN 0), statistical F1=0.143 (TP 3 FP 35 FN 1)
- Note: ABNORMAL_CONNECTION_PATTERN: rules F1=0.4 (TP 1 FP 0 FN 3), statistical F1=0.19 (TP 4 FP 34 FN 0)

## TC-013 Detection schema: PASS

Commit `fd03ddd`, 2026-12-03 21:52 UTC, 0 s. [functional.json](../evidence/final-2026-12-03/functional.json)

- ok: 8962 stored detections, all of id, detected_at_us, type, severity, confidence, source_ip, destination_ip, window, method, rule_id present (0 incomplete)
- ok: detection IDs unique
- ok: types ['ABNORMAL_CONNECTION_PATTERN', 'BRUTE_FORCE_LIKE', 'DOS_LIKE', 'PORT_SCAN']
- ok: confidence within [0,1]
- Note: the ID is assigned by the database; the Kafka DetectionEvent has none

## TC-014 Explainable alert: PASS

Commit `fd03ddd`, 2026-12-03 21:52 UTC, 0 s. [functional.json](../evidence/final-2026-12-03/functional.json)

- ok: 8962 detections carry an explanation and feature values
- ok: value is the measured feature behind the rule (> 10 ports/1 s): {'name': 'Ports Scanned', 'value': 41}
- Note: example: 'Multiple ports were checked by a single user, potentially in an attempt to find vurnabilities'; threshold and z-score are not part of the evidence, one feature per detection

## TC-015 Persistence and restart: FAIL

Commit `fd03ddd`, 2026-12-03 21:52 UTC, 18 s. [functional.json](../evidence/final-2026-12-03/functional.json)

- ok: flows/detections/windows identical after restarting database and backend: (143618, 8962, 8962)
- ok: new data is persisted after the restart
- **FAIL**: detection configuration persisted; tables: core_detection, core_networkflow, core_timewindow, core_windowflow

## TC-016 API endpoints: PASS

Commit `fd03ddd`, 2026-12-03 21:53 UTC, 6 s. [functional.json](../evidence/final-2026-12-03/functional.json)

- ok: GET /health/: 200,  records, 0.0 MB
- ok: GET /flows/: 200, 143630 records, 54.7 MB
- ok: GET /windows/: 200, 8963 records, 1.0 MB
- ok: GET /detections/: 200, 8963 records, 3.7 MB
- ok: GET /detections/8963/: 200
- ok: GET /detections/8963/window/: 200
- ok: GET /windows/8963/: 200
- ok: GET /windows/8963/statistics/: 200
- ok: GET /windows/8963/flows/: 200
- ok: GET /windows/8963/detection/: 200
- ok: GET /flows/143630/: 200
- ok: unknown id: 404
- Note: statistics exist per stored detection window only; there is no endpoint for current or overall traffic statistics
- Note: no pagination and no flow filters: /flows/ always returns the whole table

## TC-017 Dashboard: PASS

Commit `fd03ddd`, 2026-12-03 21:53 UTC, 48 s. [functional.json](../evidence/final-2026-12-03/functional.json)

- ok: overview shows 8963 detections and 143630 flows (= database)
- ok: overview shows the severity distribution {'MEDIUM': '2185', 'CRITICAL': '3082', 'LOW': '3696'}
- ok: overview renders two charts
- ok: detection list shows the database count
- ok: detail of #105 shows type, severity, source, explanation and feature value 11
- ok: traffic explorer shows the database flow count
- ok: time window page renders
- ok: new detections appear on the open page without reload (8963 -> 8964, 30 s polling)
- ok: no JavaScript errors []

## TC-018 History filters: PASS

Commit `fd03ddd`, 2026-12-03 21:53 UTC, 4 s. [functional.json](../evidence/final-2026-12-03/functional.json)

- ok: API ?type=PORT_SCAN: 1866 of 8964 records, reference 1866
- ok: API ?severity=LOW: 3697 of 8964 records, reference 3697
- ok: API ?source_ip=127.1.1.1: 1214 of 8964 records, reference 1214
- ok: API ?start_timestamp_us=2026-12-03T21%3A49%3A54.390000Z&end_timestamp_us=2026-12-03T21%3A50%3A0: 2243 of 8964 records, reference 2243
- ok: API ?type=BRUTE_FORCE_LIKE&severity=LOW&start_timestamp_us=2026-12-03T21%3A49%3A54.390000Z: 838 of 8964 records, reference 838
- ok: API ?severity=NONE: 0 of 8964 records, reference 0
- ok: history page filter (severity MEDIUM, type PORT_SCAN): 500 records, reference 500
- ok: the rendered table holds only matching rows

## TC-019 Simulator modes: FAIL

Commit `fd03ddd`, 2026-12-03 21:53 UTC, 0 s. [functional.json](../evidence/final-2026-12-03/functional.json)

- **FAIL**: modules/traffic-simulator contains an implementation (0 files besides .gitkeep)
- **FAIL**: Compose defines a simulator service
- Note: the simulator is excluded from this campaign by the project owner; scripts/system-test/fixtures.py is test data, not a simulator

## TC-020 End-to-end trace: FAIL

Commit `fd03ddd`, 2026-12-03 21:53 UTC, 31 s. [functional.json](../evidence/final-2026-12-03/functional.json)

- ok: input -> Kafka: 4644 flows carry a unique netguard-flow-id header
- **FAIL**: a correlation identifier is stored with flows or detections (columns: byte_count, confidence, destination_ip, destination_port, detected_at_us, duration_us, explanation, id, key_feature_values, method, packet_count, protocol, rule_id, severity, source_ip, source_port, start_timestamp_us, tcp_flags, type, window_id)
- **FAIL**: detections name their dataset or triggering flow (fields: type, method, rule_id, severity, confidence, src_ip, dst_ip, timestamp, window_start, duration_seconds, features, explanation)
- **FAIL**: triggering flow linked to its detection through /windows/<id>/flows/: 4 of 35 (21 detections have no linked flow at all)
- Note: same import with the detection consumer held back until all flows were stored: 20 of 35 linked, 0 without any flow (the difference is the race between the two backend consumers)

## TC-021 Sustained throughput: FAIL

Analysis and flow storage keep up in all runs; detection storage reaches 13 of 400/s. Evidence: [performance-run1.json](../evidence/final-2026-12-03/performance-run1.json). Six analysis and six flow consumer instances.

## TC-022 p95 latency: FAIL

0.02 s from Kafka; minutes from the importer. Evidence: [performance-run1.json](../evidence/final-2026-12-03/performance-run1.json). Acceptance is measured at the importer, the only entry point of the system.

## TC-023 Multiple instances: PASS

Ran in parallel, 47,080 flows complete at every stage. Evidence: [parallel-importers.txt](../evidence/final-2026-12-03/parallel-importers.txt). 

## TC-024 Single-instance failure: PASS

Commit `fd03ddd`, 2026-12-03 22:03 UTC, 464 s. [resilience.json](../evidence/final-2026-12-03/resilience.json)

- ok: importer A killed during preparation (exit 137, 0 of 148302 flows published): importer B completed 148302 of 148302
- ok: every published flow was stored exactly once: 148302 = 0 + 148302
- ok: importer A killed during publication (exit 137, 11035 of 148302 flows published): importer B completed 148302 of 148302
- ok: every published flow was stored exactly once: 159337 = 11035 + 148302
- ok: analysis crashed under load: running again True (restarts 1), detection working at the end of the load True, all consumers caught up True, longest detection delay 46.7 s
- ok: analysis crash: API stayed available
- ok: backend-flow-consumer crashed under load: running again True (restarts 1), detection working at the end of the load True, all consumers caught up True, longest detection delay 0.1 s
- ok: backend-flow-consumer crash: API stayed available
- Note: re-running the killed import publishes everything again: 148302 flows, of which 11035 are now stored twice (no resume, no de-duplication)
- Note: an importer killed during preparation has published nothing: the whole input is read and sorted first
- Note: analysis crash reconciliation: 69996 flows accepted, 69996 stored; 0 of 552 probes lost their detection, 0 detected twice
- Note: backend-flow-consumer crash reconciliation: 69994 flows accepted, 69994 stored; 0 of 552 probes lost their detection, 0 detected twice

## TC-025 Delayed/duplicate events: FAIL

Commit `fd03ddd`, 2026-12-03 22:11 UTC, 66 s. [resilience.json](../evidence/final-2026-12-03/resilience.json)

- **FAIL**: duplicated messages do not change the alerts: 4 events -> 0 alerts, the same 4 events delivered twice -> 2 alerts [{'name': 'Failed connections amount', 'value': 6}]
- **FAIL**: duplicated messages are stored once: 8 rows for 4 distinct events
- **FAIL**: delayed events give the same alerts: {'in order': [(1, 'LOW')], 'second half delayed': []}
- ok: same data under a new dataset id: identical alerts (220 and 220)
- **FAIL**: re-import with the same dataset id gives identical alerts: 220 first, 69 second, 267 differ (issue #12)
- Note: semantics for late, duplicate and replayed messages were never agreed (Test Plan appendix B); the criterion used is section 8.4: replay must not silently corrupt alerts

## TC-026 Clean deployment: BLOCKED

A fresh clone was deployed with the documented commands (24 s, images already cached) and processed all demonstration files. No independent person has repeated it.. Evidence: [clean-deployment.txt](../evidence/final-2026-12-03/clean-deployment.txt). Needs a team member who did not write the procedure.

## TC-027 Authentication: FAIL

Commit `fd03ddd`, 2026-12-03 21:59 UTC, 0 s. [security.json](../evidence/final-2026-12-03/security.json)

- **FAIL**: no credentials: {'/flows/': 200, '/windows/': 200, '/detections/': 200} (expected 401/403)
- **FAIL**: invalid bearer token: {'/flows/': 200, '/windows/': 200, '/detections/': 200} (expected 401/403)
- **FAIL**: invalid basic credentials: {'/flows/': 200, '/windows/': 200, '/detections/': 200} (expected 401/403)
- Note: no authentication classes are configured (backend/config/settings.py) and no view requires a login

## TC-028 Authorization: FAIL

Commit `fd03ddd`, 2026-12-03 21:59 UTC, 1 s. [security.json](../evidence/final-2026-12-03/security.json)

- **FAIL**: administrative API operations with role-based authorization exist (0 permission checks in the backend)
- Note: the API is read-only: {'POST': 403, 'PUT': 403, 'DELETE': 403}; it offers no administrative operation (configuration, import, deletion)
- Note: Django admin (port 8000, not proxied by the frontend): a non-staff account is refused; anonymous users are redirected to the login page

## TC-029 Validation / API abuse: FAIL

Commit `fd03ddd`, 2026-12-03 21:59 UTC, 1 s. [security.json](../evidence/final-2026-12-03/security.json)

- ok: invalid timestamp: 400 (expected 400/404 without internals)
- **FAIL**: invalid source address: 500, response exposes debug details (expected 400/404 without internals)
- **FAIL**: unknown severity: 200 (expected 400/404 without internals)
- **FAIL**: NUL character: 500, response exposes debug details (expected 400/404 without internals)
- ok: id out of range: 404 (expected 400/404 without internals)
- ok: non-numeric id: 404 (expected 400/404 without internals)
- ok: 3 MB request body: 413
- ok: 20 kB query string: 414
- **FAIL**: 300 requests in 0.4 s: status codes [200] (expected throttling, 429)
- ok: no .env file tracked, and the configured secrets appear neither in the repository nor in container logs
- ok: published ports are bound to localhost only: ['127.0.0.1:28000', '127.0.0.1:23000', '127.0.0.1:29094']; PostgreSQL is not published
- Note: one unauthenticated GET /flows/ returns the complete table (0 rows, 0.0 MB): an amplification risk without pagination

## TC-030 Automated testability: FAIL

All suites run with one command; the analysis suite fails with 39 failures and 1 error. Evidence: [module-suites.txt](../evidence/final-2026-12-03/module-suites.txt). The other suites pass, locally and in CI.

## TC-031 Operational logs: FAIL

Commit `fd03ddd`, 2026-12-03 21:59 UTC, 46 s. [security.json](../evidence/final-2026-12-03/security.json)

- ok: importer logs start, finish and ingestion id
- ok: importer reports every rejected record with a reason code (8)
- ok: flow consumer logs persisted batches
- ok: analysis logs the dataset it works on
- ok: detection consumer logs each stored detection
- **FAIL**: analysis logs the creation of a detection
- **FAIL**: backend consumer logs carry the dataset or ingestion id, so a flow can be followed across modules
- ok: flow consumer reports an invalid message with topic, partition and offset
- ok: a database outage is logged by the flow consumer
- ok: flows received during the outage are stored afterwards: 9 of 9
- ok: start-up events are logged

## TC-032 No production dependency: PASS

Commit `6481ee1`, 2026-12-03 23:12 UTC, 95 s. [security.json](../evidence/final-2026-12-03/security.json)

- ok: containers have no route to external networks
- ok: port-scan: import exit 0, 4644 flows delivered, +4644 flows and +220 detections stored
- ok: dos-http-flood: import exit 0, 15491 flows delivered, +15491 flows and +219 detections stored
- ok: brute-force: import exit 0, 3997 flows delivered, +3997 flows and +61 detections stored
- ok: abnormal-surge: import exit 0, 14267 flows delivered, +14267 flows and +455 detections stored
- ok: API answers through the frontend on the isolated network
- Note: external access is needed only to build images and download public sample captures

## TC-033 Documentation completeness: PASS

Start, demonstration, Kafka check, module and system tests executed as documented; outdated parts corrected first. Evidence: [clean-deployment.txt](../evidence/final-2026-12-03/clean-deployment.txt). 

## TC-034 Quality evaluation: PASS

Commit `3911748`, 2026-12-03 22:56 UTC, 148 s. [quality.json](../evidence/final-2026-12-03/quality.json)

- ok: quality-evaluation: all metrics computed for both methods
- ok: quality-evaluation-other-service: all metrics computed for both methods
- Note: quality-evaluation: 7117 detections
- Note: quality-evaluation-other-service: 8277 detections
- Note: numerical acceptance thresholds were never set by the team (Test Plan section 8.3): acceptance of these values is a pending team decision

## TC-035 Configurable thresholds: PASS

Commit `fd03ddd`, 2026-12-03 21:54 UTC, 119 s. [functional.json](../evidence/final-2026-12-03/functional.json)

- ok: default threshold 10: 8 ports no detection, 15 ports detection
- ok: threshold changed to 5: 8 ports detected, first alert at [6] ports (expected 6)
- ok: default restored: 8 ports no detection
- Note: thresholds are Python constants (modules/analysis/Scripts/Config.py): changing them needs a rebuilt image or a mounted file plus a restart

## TC-036 Severity/confidence validity: PASS

Commit `fd03ddd`, 2026-12-03 21:56 UTC, 1 s. [functional.json](../evidence/final-2026-12-03/functional.json)

- ok: severities {'LOW': 3824, 'MEDIUM': 2224, 'CRITICAL': 3139}
- ok: confidence in [0,1]: min 0.0, max 1.0
- ok: all 9187 severity/confidence pairs identical in the API
- Note: HIGH is never produced: FlowHandler.JudgeSeverity returns only LOW, MEDIUM or CRITICAL
