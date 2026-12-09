# Stage 3: final stabilisation and presentation readiness

Executed 8–9 December 2026 on base commit `46dbbec` (branch `main`) plus the uncommitted Stage 2 and Stage 3 changes.

- **Machine:** one laptop, WSL2, 22 threads, 15 GB RAM, Docker Compose v2.
- **System tests:** on the isolated Compose project `netguard-systest` (ports 23000/28000/29094). Every stage starts
  from an empty stack.
- **Demonstration:** rehearsed on `netguard-systest-demo` (ports 23100/28100/29194). The normal stack was not touched.
- **Evidence:** `test-results/phase3-final/` (JSON, logs, screenshots, `images.txt` with the image ids).
- **Commands:** [CI_CD.md](CI_CD.md). **Captures:** [TEST_DATA_MANIFEST.md](TEST_DATA_MANIFEST.md).
  **Demonstration:** [DEMO.md](DEMO.md). **Limitations:** [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).
- **Not done:** nothing was committed or pushed. No detection was injected, no simulator was added, and no capture was
  modified.

## 1. Summary

| Area | Stage 2 | Stage 3 (final build) |
|---|---|---|
| Mandatory anomaly types detected end-to-end from PCAP | Port Scan, DoS-like; Statistical | **all five:** Port Scan, DoS-like, Brute Force-like, Abnormal Connection Pattern (rule-based), Statistical |
| PCAP scenarios | 7 of 9 PASS | **12 of 12 PASS** |
| Functional cases (TC-001 … TC-036) | 4 failed | **19 of 20 PASS**. Only TC-019 fails: the simulator (F14), which is withdrawn |
| Security and invalid Kafka messages | TC-031, TC-037 FAIL | **6 of 6 PASS** |
| Resilience (extended) | not run | TC-024, EXP-01, EXP-02 PASS. **TC-025 FAIL** (one criterion: 30 s late events) |
| Detection quality | rule-based Abnormal never ran | rule F1 (all types) **0.50**; see §5. **TC-011 FAIL** (one criterion) |
| NFR01 throughput | FAIL (2,444 flows/s) | **PASS**: more than 5,600 flows/s in every stage over 300 s, with one analysis instance |
| NFR02 latency | NOT VERIFIED (p95 132.6 s) | **PASS with 2 analysis instances** (p95 2.22 s); FAIL with 1 (p95 3.47 s) |
| Module suites | analysis 28, backend –, frontend – | analysis **42**, backend **46**, frontend **44**: all pass; importer, contracts and kafka suites pass |
| Requirements (24) | 9 verified | **22 verified, 2 partial** (F07, NFR04) |

## 2. Changes per component

### Analysis (`modules/analysis/Scripts`)

| Change | Why |
|---|---|
| **Windows (F05):** rollover *before* a flow is counted; windows are tumbling, `[start, start + W]` with an inclusive end; the convention is documented in `Config.py`. | TC-006: a scan spread over more than a window raised the window's alert |
| **State per dataset id** (`netguard-dataset-id`), evicted when idle (`NETGUARD_DATASET_IDLE_SECONDS`) | #9: imports changed each other's alerts |
| **Replay detection:** a new import that starts more than 60 s before the dataset's newest event starts from a fresh state | #12: a re-import under the same dataset id gave different alerts (TC-025) |
| **Rule-based Abnormal Connection Pattern enabled** after the first closed window. It fires when a window has more than 3× the baseline mean flows (at least 50/200/1000 flows per 1/10/60 s), or more than the absolute ceilings. | F06: `shouldSendPatternAlerts` was never set, so the rule never ran |
| **Byte ceilings** `AvgPacketSize` 1 MB/10 MB/10 MB → 50 MB/500 MB/3 GB (50 MB/s, bulk transfer) | the old ceilings lay below normal browsing (about 1 MB/s) and fired in every normal block of the calibration set |
| **Brute Force:** counts only short connections (≤ 5 s) closed by the service; thresholds 5/20/60 → 12/25/60 | Slowloris keep-alive connections and browser bursts (2 page loads × 6 parallel connections) were counted as login attempts |
| **Attribution:** detections name the client (the non-service end) as source and the service as destination | Brute Force alerts named the server as attacker |
| **Features (F03)** in every detection: packets/s, bytes/s, connections, unique destination ports and addresses, new connections/s; Z-score for statistical detections; explanations with value and threshold | #22, F09 |
| Per-host statistical checks off by default (`NETGUARD_PER_HOST_STATISTICAL`); the window-level z-score method is always on | they compared one host with the mean of all hosts and flagged ordinary busy hosts |
| **Strict FlowEvent v1 validation** (`Decoder.validate`): an invalid message is logged with its reason, skipped and committed | #31, TC-037: one bad message stopped processing |
| **Provenance headers** on each detection: `netguard-detection-id` (deterministic uuid5), dataset, ingestion, trigger flow id and start, `netguard-trigger-late`, input acceptance time | F15, NFR02 measurement, backend deduplication |
| Configuration published at start to `analysis.config` | F10, #23 |
| Batches of 2,000 flows (`NETGUARD_ANALYSIS_BATCH`), one commit per batch (max offset per partition); timestamps with microsecond precision; logging of datasets, detections and statistics | #35 (10 flows per batch with a synchronous commit); TC-031 |
| **Speed:** evidence features are built only for alerts that are published, and the rule enum uses identity hashing | about 2× the analysis throughput (§6) |

### Backend (`backend/core`)

- **Models:** provenance fields on `NetworkFlow` (flow, ingestion and dataset id; unique per ingestion and flow) and on
  `Detection` (event id unique, dataset, ingestion, trigger flow). New `AnalysisConfiguration`. Indexes. Migration
  `0005_provenance_config_indexes`.
- **Consumers** (`_kafka_base.py`, `contract.py`):
  - validation against the v1 contracts; invalid messages are logged with topic, partition and offset, then skipped;
  - a database outage is retried without losing messages;
  - redelivered flows and detections are stored once;
  - configuration messages are stored.
- **API:**
  - pagination (`limit`/`offset`, default 500, max 5,000) and flow filters;
  - detection filters `method` and `dataset_id`;
  - `GET /api/detections/<id>/flows/` (traceability);
  - `GET /api/config/` (F10);
  - `GET /api/statistics/`;
  - window statistics with unique destinations and the new-connection rate;
  - window flows are the flows active in the window (overlap), not only those starting in it. A long flow (e.g. a
    Slowloris connection) is emitted by the importer when it ends and counted by the analysis then, so it belongs to
    the evidence of that window.
- **Admin:** registrations (staff only). **Logs:** with timestamps.

### Frontend

- Window statistics show the new features.
- The detection detail shows the input provenance.
- The overview uses the server totals (`/api/statistics/`, page counts), because the lists are paginated.

### Infrastructure and tests

- `init-topics.sh`: topic `analysis.config`; `flows.normalized` uses LogAppendTime (broker acceptance time, NFR02).
- `compose.yaml`: the analysis environment variables.
- **Synthetic captures:** `normal-baseline.pcap` and `brute-force-lab.pcap` added; `make_abnormal_pcap.py --kind`.
- **System tests:**
  - stale test code fixed: TC-015, -016, -017, -018, -020, -024, -036 still assumed an API without login or
    pagination, or a removed table;
  - the test publisher sends the importer's headers;
  - the harness retries after throttling and logs in again after an invalidated session.
- **New unit tests:** `WindowFeatureTests` (12) and `ReplayTests` (2). The known-defects suite for #9 now passes.

## 3. Tests before and after

| Suite | Stage 2 | Stage 3 final |
|---|---|---|
| analysis unit tests | 28 pass | 42 pass (AlertTests 16, BasicTests 2, DetectionTests 3, KafkaBatchTests 3, ProfileRegressionTests 3, StressTests 1, WindowFeatureTests 12, ReplayTests 2) |
| known-defects (#9) | FAIL (defect present) | PASS (defect fixed) |
| backend (Django) | – | 46 pass |
| frontend (lint, tests, build) | – | 44 pass, lint and build OK |
| functional | TC-004, -006 FAIL; -015 … -020, -036 not run | 19/20 PASS (TC-019 withdrawn F14) |
| security | TC-031, TC-037 FAIL | 6/6 PASS |
| quality | 3 PASS (measurements) | TC-012, TC-034 PASS; TC-011 FAIL |
| resilience-extended | not run | TC-024, EXP-01, EXP-02 PASS; TC-025 FAIL |
| scenarios | 7/9 PASS | 12/12 PASS |
| importer, contracts, Kafka integration | – | 190, 11 and 2 pass |

**Builds behind the evidence:** module suites, functional (19/20) and scenarios (12/12) ran on the final images
(`test-results/phase3-final/images.txt`). Security, quality and resilience-extended ran on the build before the last two
changes: lazily computed evidence features and enum hashing (no change to any decision), LogAppendTime on `flows.normalized` (latency timestamps only) and window flows by overlap (API only). They were
not repeated.

**Demo rehearsal (9 December 2026, demo stack, fresh data):**
- `scripts/run_demo.py --check`: all captures present;
- the menu run `a` passed 7 of 8 items. Item 7 (multiple importers) failed its trace check, because of the late-flow
  artifact described in §8. Two repeats of item 7 passed;
- stop and restart (`docker compose stop` / `start`): data kept; `--check` healthy; synscan PASS;
- found and fixed during the rehearsal: docker subprocesses read the menu's stdin, so piped input was lost. They now get
  `stdin=DEVNULL` (`lib.run`, `scenario.py`, `run_demo.py`).

**Reproduce:**
- Module suites: `scripts/test-modules.sh`.
- System tests:
  `scripts/system-test/run-campaign.sh test-results/phase3-final defects functional security scenarios quality resilience-extended`
  (about 50 min).
- Performance: `… performance`.

## 4. Scenario results (final build)

Each scenario imports the capture with the real importer under a new dataset id, after restarting the analysis with the
scenario's serviceIp, which is verified through `GET /api/config/`.

**Acceptance:**
- at least one detection of the expected type and method that involves the scenario's hosts (and its interval);
- valid mandatory fields;
- the detection is retrievable through the API with its window and dataset;
- the triggering flow is stored and lies in the window;
- all flows and detections are stored.

| Scenario | Capture | serviceIp | Expected | Result | Expected detections | Other detections (observations) |
|---|---|---|---|---|---|---|
| normal | normal-baseline.pcap (synthetic) | 198.18.0.10 | no RULE detection | **PASS** | – | 6 statistical (false positives of that method) |
| normal-real | smallFlows.pcap | 184.0.48.150 | none required | **PASS** | – | 9 on unlabelled traffic |
| smoke | dns.cap | 184.0.48.150 | none | **PASS** | – | 0 |
| synscan | synscan.pcapng | 64.13.134.52 | PORT_SCAN, RULE | **PASS** | 24 RULE (172.16.0.8 → 64.13.134.52) | none |
| slowloris | Slowloris capture | 192.168.1.100 | DOS_LIKE, RULE | **PASS** | 19 RULE (192.168.1.101 → .100) | Abnormal rule and statistical during the connection surge; 0 Brute Force (Stage 2: 12) |
| brute-force | brute-force-lab.pcap (synthetic) | 198.18.0.10 | BRUTE_FORCE_LIKE, RULE in 12:01:00–12:01:30 | **PASS** | 16 RULE (198.19.66.6 → 198.18.0.10) | 4 statistical |
| brute-https | Brute HTTPS (supplementary) | 184.0.48.150 | none required | **PASS** | – (stays below the thresholds, see KNOWN_LIMITATIONS) | 205, nearly all statistical |
| abnormal | abnormal-surge.pcap (synthetic) | 198.18.0.10 | ABNORMAL, RULE in the surge | **PASS** | 33 RULE | 3 statistical outside the surge |
| statistical | abnormal-surge.pcap (synthetic) | 198.18.0.10 | ABNORMAL, STATISTICAL in the surge | **PASS** | 22 STATISTICAL | as above |
| multi-importer | Slowloris split in 2, concurrent | 192.168.1.100 | DOS_LIKE, RULE | **PASS** | 18 RULE | all 30,847 flows stored; the multiset of flows equals one importer |
| resilience | Slowloris + analysis SIGKILL | 192.168.1.100 | DOS_LIKE, RULE | **PASS** | 19 RULE | restart after about 4 s; all flows stored |
| resilience-consumer | Slowloris + flow consumer SIGKILL | 192.168.1.100 | DOS_LIKE, RULE | **PASS** | 19 RULE | all flows stored once |

## 5. Detection quality (labelled fixtures, held-out evaluation set)

The evaluation set has 40 blocks of 120 s, with 4 episodes of each type and 24 normal blocks (`fixtures.py`, seed
9203, serviceIp 127.1.1.1). The thresholds changed in Stage 3 were checked on the separate **calibration** set (seed
4101) and justified by traffic behaviour. The evaluation set was run once with the final configuration and not used for
tuning.

| Type | Rule-based P / R / F1 / FPR / FNR (Stage 3) | Stage 2 rule F1 | Statistical P / R / F1 / FPR (Stage 3 = Stage 2) |
|---|---|---|---|
| PORT_SCAN | 1.00 / 0.75 / 0.857 / 0.00 / 0.25 | 0.857 | – / 0 / – / 0 |
| DOS_LIKE | 0.667 / 0.50 / 0.571 / 0.028 / 0.50 | 0.571 | – / 0 / – / 0 |
| BRUTE_FORCE_LIKE | 0.30 / 0.75 / 0.429 / 0.194 / 0.25 | 0.444 (R 0.50) | – / 0 / – / 0 |
| ABNORMAL_CONNECTION_PATTERN | 0.25 / 0.75 / 0.375 / 0.25 / 0.25 | – (rule never ran) | 0.105 / 0.50 / 0.174 / 0.472 |
| all types | 0.393 / 0.688 / **0.50** / 0.118 / 0.312 | – | 0.105 / 0.125 / 0.114 / 0.118 |
| anomaly vs normal | 0.737 / 0.875 / 0.80 / 0.208 / 0.125 | – | 0.579 / 0.688 / 0.629 / 0.333 |

- **TC-011 fails on one criterion.** The statistical method detects 2 of the 4 Abnormal episodes, and the rule-based
  method detects the same ones and more, so no episode is found *only* by the statistical method. Leaving anomalous
  windows out of the baseline would find the fan-out episode on the calibration set, but it raised statistical false
  positives from 4 to 20 normal blocks, so it was not adopted.
- The team has set no minimum quality figures (Test Plan §8.3), so the values are measurements, not a pass criterion.
- The real captures have no per-flow labels. Their extra detections are listed in §4 as observations.

## 6. Performance (NFR01, NFR02)

**Workload.** bigFlows.pcap (42,755 flows per import) through **4 real importers** that re-import it
continuously for at least 300 s. Each import has its own dataset id. One flow consumer, one detection consumer,
Kafka (single broker, 6 input partitions) and PostgreSQL run on the same laptop as the load generator.

**Throughput** is reported for the best 300 s window of each stage: published to Kafka, analysed (committed by the
analysis) and stored in PostgreSQL. **Latency (NFR02)** is measured per detection, from the Kafka timestamp of the input
flow that completed the evidence (header `netguard-input-accepted-ms`) to the Kafka timestamp of the detection. From run
D on, the input topic uses LogAppendTime, so the start is the broker's acceptance of the flow. Before that it was the
importer's creation time, which is slightly stricter.

| Run | Analysis | Published / analysed / stored (flows/s, best 300 s) | Flows (all stored) | Latency p50 / p95 / max | NFR01 | NFR02 |
|---|---|---|---|---|---|---|
| Stage 2 formal | 1 instance, 10 flows per batch | 4,348 / 2,444 / 4,264 | 1,368,160 | backlog p95 132.6 s | FAIL | NOT VERIFIED |
| A | 1 instance, before optimisation | 5,687 / 5,674 / 5,620 | 1,710,200 | 0.51 / 5.21 / 6.74 s | PASS | FAIL |
| B | 2 instances, before optimisation | 5,694 / 5,701 / 5,654 | 1,881,220 | 0.36 / 3.39 / 7.14 s | PASS | FAIL |
| C | 1 instance, optimised | 5,881 / 5,807 / 5,773 | 1,881,220 | 0.32 / 3.53 / 4.91 s | PASS | FAIL |
| D | 1 instance, optimised, LogAppendTime | 5,895 / 5,849 / 5,807 | 1,881,220 | 0.31 / 3.47 / 4.75 s | **PASS** | FAIL |
| **E** | **2 instances** (`ANALYSIS_REPLICAS=2`), optimised, LogAppendTime | **5,884 / 5,857 / 5,788** | 1,881,220 | **0.26 / 2.22 / 4.38 s** | **PASS** | **PASS** |

- **NFR01: PASS.** With the default single analysis instance (run D), all three stages sustained more than 5,000
  flows/s over 300 s, and every published flow was stored.
- **NFR02: PASS with two analysis instances (run E), FAIL with one (run D, p95 3.47 s).** The load generator is not
  paced: four importers publish in bursts of up to 9,700–10,000 flows/s (best 10 s). One instance analyses at most
  about 7,900 flows/s, so a backlog builds during the bursts. With two instances it does not. Two instances are a
  supported configuration since Stage 3: flows are keyed by dataset id and the state is per dataset, so each import is
  processed by exactly one instance.
- **Resources in run E** (docker stats, average / maximum CPU in % of one thread; maximum memory):
  - analysis: 28 / 99 % and 27 / 105 %, 147 and 141 MiB;
  - flow consumer: 69 / 78 %, 436 MiB;
  - Kafka: 60 / 296 %, 1.1 GB;
  - PostgreSQL: 27 / 63 %, 439 MiB;
  - each importer: about 99 % (one thread), 47 MiB.
- **Optimisation between A/B and C–E.** Evidence features are now built only for published alerts, and the rule enum
  uses identity hashing. This halved the analysis CPU time per flow. Detection results are unchanged (offline replay of
  all captures; unit tests).
- **Diagnostic** (3 importers, one import each, 17 s, before optimisation): 7,821 flows/s published, 6,808 analysed and
  stored, latency p95 2.34 s. This run is too short for a verdict.
- **Conditions:** each configuration was run once. The machine is a laptop, with the load generator on the same
  machine. The figures are not those of a reference server.

Evidence: `performance-formal-1-analysis.json` (D), `performance-formal-2-analysis.json` (E),
`performance-formal-1-analysis-createtime.json` (C), `performance-formal-*-before-optimisation.json` (A, B),
`performance-diagnostic.json`.

**Reproduce:**
- `scripts/system-test/run-campaign.sh test-results/x performance` (one instance);
- `ANALYSIS_REPLICAS=2 scripts/system-test/run-campaign.sh test-results/x performance` (two instances).

## 7. Requirement coverage

The full matrix is in [REQUIREMENTS_TRACEABILITY.md](REQUIREMENTS_TRACEABILITY.md). Summary:

| Verdict | Requirements |
|---|---|
| **VERIFIED (22)** | F01, F02, F03, F04, F05, F06, F08, F09, F10, F11, F12, F13, F15; NFR01; NFR02 (with 2 analysis instances); NFR03; NFR05 (independent repetition pending); NFR06, NFR07, NFR08, NFR09, NFR10 |
| **PARTIAL (2)** | **F07**: TC-011 fails its criterion "episodes found only by the statistical method". **NFR04**: TC-025 fails its criterion "30 s late events give the same alerts" (no allowed lateness). |
| NOT MET / NOT VERIFIED | none |
| withdrawn | F14 (TC-019 fails and is not counted) |

The result is therefore **22 of 24 verified, not 24 of 24.**

## 8. Remaining limitations

See [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md). The most important ones:
- **No allowed lateness.** Flows that arrive after their window has closed count in the open window (TC-025).
- **Concurrent importers and late flows.** When two importers of one dataset drift apart in event time, the slower one's flows are counted in the open window. In the demo rehearsal, 2 to 5 of the 13 to 17 DOS_LIKE detections of each multi-importer run lay in a window without flows of the attacker pair, and the scenario's trace check failed in 1 of 4 runs (campaign PASS, rehearsal FAIL, 2 repeats PASS). Fixing this needs allowed lateness or late-flow dropping per window size in the analysis; this was not done on the presentation day.
- **One monitored service per analysis.** Changing `NETGUARD_SERVICE_IP` needs a restart.
- **Statistical false positives** on benign traffic.
- The Brute HTTPS capture is not detected (its timestamps are outside the thresholds). Brute Force is shown with a
  synthetic laboratory capture.
- Single Kafka broker and single PostgreSQL. Kafka has no authentication.
- Performance was measured on one laptop.

## 9. Presentation guide

Full details: [DEMO.md](DEMO.md).

1. **Before:**
   - `export NETGUARD_DEMO_PASSWORD=<your password>`;
   - `scripts/run_demo.py --check`, and if the stack is down, `scripts/run_demo.py` (answer `y`);
   - open <http://127.0.0.1:23100> and log in as `demo`.
2. **Run:** `scripts/run_demo.py`, then in the menu:
   - 1 Normal;
   - 2 Port Scan;
   - 3 DoS-like;
   - 4 Brute Force-like;
   - 5 Abnormal (rule-based);
   - 6 Statistical;
   - 7 two importers;
   - 8 analysis killed and recovered.

   Each scenario takes 15–60 s. After each one, open the printed link `/detections/<id>`.
3. **Show per detection:**
   - type, method, severity, confidence;
   - the explanation with value and threshold;
   - the features;
   - the window and its statistics;
   - Input Provenance: dataset, import, triggering flow.
4. **Mention:**
   - the synthetic fixtures are labelled as such and generated offline;
   - the Brute HTTPS capture is supplementary;
   - TC-011 and TC-025 fail one criterion each;
   - the performance figures of §6 and their conditions.
5. **If something goes wrong:**
   - menu `r` resets the demo data;
   - `COMPOSE_PROJECT_NAME=netguard-systest-demo docker compose restart analysis` restarts the analysis;
   - each scenario can also be run directly, e.g. `scripts/run_demo.py 2`.
