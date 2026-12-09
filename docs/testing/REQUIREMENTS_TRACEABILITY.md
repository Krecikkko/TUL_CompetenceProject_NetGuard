# Requirements traceability

**Current verdicts: Stage 3, 9 December 2026** (base `46dbbec` plus the uncommitted Stage 2 and Stage 3 changes; all
evidence in `test-results/phase3-final/`, summarised in [PHASE3_REPORT.md](PHASE3_REPORT.md)). F14 (simulator) is
withdrawn, so 24 mandatory requirements remain.

**Verdict rule:**
- **VERIFIED**: every mapped test passed on the final build.
- **PARTIAL**: the requirement works, but one mapped criterion failed. The failed criterion is named.
- **NOT MET**: the requirement is not fulfilled.
- **NOT VERIFIED**: there is not enough evidence.

| Requirement | Part of the system | Evidence (Stage 3 final campaign) | Verdict | Stage 2 |
|---|---|---|---|---|
| F01 Data ingestion | pcap-importer | TC-001, TC-002 PASS; 12 PCAP scenarios imported by the real importer | **VERIFIED** | VERIFIED |
| F02 Flow extraction | pcap-importer | TC-003 PASS; split capture gives the same flows as the whole file (multi-importer) | **VERIFIED** | PARTIAL |
| F03 Feature extraction | analysis, backend | TC-004 PASS: packets/s, bytes/s, connections, unique destination ports and addresses, new connections/s, in the detection evidence and in the window statistics | **VERIFIED** | NOT MET |
| F04 Stream processing | Kafka, analysis, consumers | TC-005 PASS; TC-037 PASS (invalid messages rejected, logged, not stored, nothing blocked) | **VERIFIED** | PARTIAL |
| F05 Time windows | analysis | TC-006 PASS (1/10/60 s boundaries); window convention documented in `Config.py` | **VERIFIED** | NOT MET |
| F06 Rule-based detection | analysis | TC-007, -008, -009, -010, -034, -035 PASS. Scenarios PASS: Port Scan (synscan), DoS-like (Slowloris), Brute Force-like (laboratory fixture), Abnormal Connection Pattern (rule-based) | **VERIFIED** | NOT MET |
| F07 Second detection method | analysis | TC-012, TC-034 PASS; scenario `statistical` PASS. **TC-011 FAIL** on one criterion: no labelled episode is found *only* by the statistical method, because both methods find the same Abnormal episodes. | **PARTIAL** | VERIFIED |
| F08 Classification | analysis, backend | TC-013, TC-036 PASS; field checks in every scenario | **VERIFIED** | VERIFIED |
| F09 Explainability | analysis | TC-014, TC-035 PASS; explanations name the value and the threshold; evidence features | **VERIFIED** | VERIFIED |
| F10 Database | backend | TC-015 PASS (persistence across a restart; detector configuration stored, `GET /api/config/`), TC-036 PASS | **VERIFIED** | NOT MET |
| F11 REST API | backend | TC-016 PASS (paginated lists, details, statistics, 404) | **VERIFIED** | PARTIAL |
| F12 Dashboard | frontend | TC-017 PASS (overview with totals, list, detail, flows, window, live update, no JS errors); demo rehearsal | **VERIFIED** | NOT VERIFIED |
| F13 Filtering | backend, frontend | TC-018 PASS (time, type, severity, source, method; history page) | **VERIFIED** | PARTIAL |
| F14 Simulator | – | withdrawn; TC-019 FAIL (no simulator), not counted | – | – |
| F15 Traceability | all modules | TC-020 PASS (dataset id, ingestion id, triggering flow id on every detection; 52 of 52 trigger flows linked); trace check in every anomaly scenario. With concurrent importers, 2 to 5 detections per run have a stored trigger flow but an empty window flow list (late flows, KNOWN_LIMITATIONS); the multi-importer trace check failed in 1 of 4 runs | **VERIFIED** | NOT MET |
| NFR01 5,000 flows/s for 300 s | all modules | performance-formal, bigFlows.pcap through 4 importers, 1 analysis instance: best 300 s 5,895 published / 5,849 analysed / 5,807 stored flows/s, all 1,881,220 flows stored ([PHASE3_REPORT.md §6](PHASE3_REPORT.md#6-performance-nfr01-nfr02)) | **VERIFIED** | FAIL |
| NFR02 p95 ≤ 3 s at 5,000 flows/s | importer, analysis | performance-formal with **2 analysis instances** (`ANALYSIS_REPLICAS=2`): p95 2.22 s at 5,884 flows/s (broker acceptance → detection). With 1 instance: p95 3.47 s (FAIL) | **VERIFIED** (with 2 analysis instances) | NOT VERIFIED |
| NFR03 Scalability | importer, analysis | scenario `multi-importer` PASS in the campaign and 2 further runs (two concurrent importers, all flows stored, DoS detected); 1 of 4 runs failed its trace check (late-flow artifact, KNOWN_LIMITATIONS) | **VERIFIED** | VERIFIED |
| NFR04 Resilience | Compose, all modules | TC-024 PASS (importer, analysis and flow consumer killed under load: no loss, nothing detected twice); scenarios `resilience`, `resilience-consumer` PASS; EXP-01, EXP-02 PASS (poison messages). **TC-025 FAIL** on one criterion: a port scan whose second half arrives 30 s late is not detected (no allowed lateness). Duplicates and replays pass. | **PARTIAL** | NOT MET |
| NFR05 Reproducible deployment | Compose, README | each campaign stage deploys the stack from scratch with the documented commands (`stack.sh fresh`, 7 stages); the demo stack is deployed per [DEMO.md](DEMO.md). TC-026's condition "repeated by an independent team member" is not fulfilled. | **VERIFIED** (independent repetition pending) | NOT VERIFIED |
| NFR06 API security | backend | TC-027, -028, -029 PASS (session login, read-only API, validation, throttling); TC-037 PASS (Kafka messages validated). Kafka itself has no authentication (localhost and isolated network only). | **VERIFIED** | PARTIAL |
| NFR07 Testability | all modules | module suites (importer, analysis 42 tests, contracts, kafka, backend, frontend) and the scripted campaign | **VERIFIED** | VERIFIED |
| NFR08 Observability | all modules | TC-031 PASS (dataset and ingestion in the logs of every module, detections logged, invalid messages and database outages logged), TC-020 PASS | **VERIFIED** | NOT MET |
| NFR09 No production dependency | Compose, fixtures | TC-032 PASS | **VERIFIED** | VERIFIED |
| NFR10 Documentation | docs | README (start, configuration), [DEMO.md](DEMO.md), [CI_CD.md](CI_CD.md), [TEST_DATA_MANIFEST.md](TEST_DATA_MANIFEST.md), [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md); the demonstration was rehearsed from DEMO.md | **VERIFIED** | NOT VERIFIED |

Details of each test are in the JSON and log files of `test-results/phase3-final/`. The campaign of 4 December 2026 is in
[TEST_CASE_RESULTS.md](TEST_CASE_RESULTS.md) (history). The Stage 2 verdicts are in
[PHASE2_REPORT.md §11](PHASE2_REPORT.md#11-requirement-coverage).
