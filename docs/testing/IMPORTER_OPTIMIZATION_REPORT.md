# Importer Optimization Verification Report

**Date:** 2026-12-05  
**Verification branch:** `test/importer-optimization-verification`  
**Candidate commit:** `597a4116220c875106292e888bf97f0cf5be204a` (NFR_01 importer optimization)  
**Main baseline commit:** `f94886c` (Merge PR #16)  
**Developer:** Kaczka (jbabaniuk@gmail.com)  
**Verified by:** DevOps / Testing (via Claude Code)

Evidence: `docs/evidence/importer-optimization-2026-12-05/`

---

## 1. Implementation Reviewed

### Branch
`origin/importer_optimization` — one commit ahead of `origin/main` (fast-forward).  
19 files changed, all within `modules/pcap-importer/`.

### Summary of Changes

| Area | Change |
|---|---|
| `datasets/processing.py` | New: `DatasetRecordProcessor` and `parallel_outcomes()` using `ProcessPoolExecutor` with forkserver/spawn context. Per-record processing (conversion, validation, serialisation) runs in worker processes; the main process receives outcomes in input order and handles output/publication. |
| `serialize.py` | New: `check_and_serialize()` centralises cross-field validation + JSON serialisation for all pipelines. Flows are now serialised **once**; the same bytes go to both `flows.jsonl` and Kafka. |
| `contract.py` | Fast-path validator for the exact FlowEvent v1 schema (avoids full `jsonschema` on every flow). Full validation is used as fallback for unusual values. |
| `validation.py` | IP version cache (`_VERSION_CACHE`) — avoids repeated `ipaddress.ip_address()` calls per record. |
| `kafka_sink.py` | Producer tuning: `linger.ms=20`, `batch.size=1_000_000`, `batch.num.messages=10_000`, `compression.type=lz4`, `queue.buffering.max.messages=500_000`. Idempotent producer (`enable.idempotence=True`, `acks=all`). |
| `config.py` | Added `workers` field (0 = auto by input size and CPU count; 0 for small files, up to 8 for large files). |
| `pipeline.py` | `ingest_flow_dataset` delegates to `parallel_outcomes()` when workers > 1. All pipelines use `check_and_serialize()`. |
| `tests/test_throughput.py` | New: 5 tests verifying parallel == serial output, fast-path contract == full validation, key modes. |
| `scripts/bench_dataset.py` | New: microbenchmark script. |
| Documentation | Updated `DESIGN.md`, `HOW_TO_RUN.md`, `IMPLEMENTATION_REPORT.md`; new `ANALYSIS_INTEGRATION.md`. |

### Identified Risks

1. **Memory increase**: parallel mode holds up to `4 × workers × 1000` records in transit. At 8 workers, up to 32,000 records in memory at once. Measured peak: 335–346 MiB (vs 67 MiB historical). Acceptable for importer-only operation.
2. **Kafka key change**: default key changed from `src_ip` to `dataset`. Keeps each dataset on one partition, so the flows of one import keep their publication order. Incompatible with any consumers that relied on `src_ip` co-partitioning. This does not isolate Analysis state between datasets and does not reorder flows inside a dataset (see section 5).
3. **PCAP ordering unchanged**: PCAP flows are still published in close-order, not by end-time. Issue #11 persists for PCAP inputs.

---

## 2. Test Results

| Test Suite | Tests | Passed | Failed | Duration | Status |
|---|---:|---:|---:|---:|---|
| Importer (candidate) | 190 | 190 | 0 | 2.67 s | **PASS** |
| Importer (main baseline) | 185 | 185 | 0 | 2.03 s | PASS |
| Contracts (candidate) | 11 | 11 | 0 | 0.08 s | **PASS** |
| Contracts (main baseline) | 11 | 11 | 0 | 0.08 s | PASS |

5 new tests in `test_throughput.py` are added by the developer:
- `test_parallel_output_equals_serial` — JSONL parallel == serial (output files, Kafka messages, all counters)
- `test_parallel_csv_equals_serial` — CSV parallel == serial
- `test_automatic_workers_stay_serial_for_small_inputs` — auto-worker threshold
- `test_contract_fast_path_agrees_with_full_validation` — 1,000+ variants checked
- `test_message_key_modes` — all three key modes + invalid mode rejection

No existing test assertions were weakened.

**Commands:**
```bash
# From worktree /tmp/netguard-verify
RESULTS_DIR=test-results/importer-optimization bash scripts/test-modules.sh importer contracts
```

---

## 3. Performance Comparison

### How the figures are measured

- **Throughput counts delivered flows, not locally queued ones.** `importer_flows_per_s` = normalized flows ÷ `processing_duration_ms` from the importer report. The importer takes that duration in `pipeline.finish()` *after* `KafkaPublisher.end()`, which calls `producer.flush()` and waits for broker acknowledgements (`acks=all`, idempotent producer). Messages still in the local librdkafka queue therefore extend the measured time. Both runs reported status `COMPLETED` (any undelivered message adds a warning), and `core_networkflow` grew by exactly 1,500,000 rows.
- **Memory includes the worker processes, but it is sampled.** Peak memory is the highest `docker stats` value for the importer container (`pcap-importer-run`). The container's cgroup holds the main process, the forkserver and all worker processes, so the workers are counted. Each `docker stats --no-stream` call takes about 1–2 s and Docker excludes the page cache, so a short peak between samples may be missed. Read the figure as a lower bound on the true peak.
- **Run 1 has no raw output file.** The capacity script writes to one fixed file, which run 2 overwrote. The run 1 figures below were copied from the session console. Run 2 is backed by `capacity-run2.json`, and the verdict holds on run 2 alone.

### Full-size benchmark (1,500,000-flow DS-07 dataset, real Kafka broker)

| Metric | Historical baseline | Optimized run 1 | Optimized run 2 | Target | Verdict |
|---|---:|---:|---:|---:|---|
| Input flows | 1,500,000 | 1,500,000 | 1,500,000 | — | — |
| Status | COMPLETED | COMPLETED | COMPLETED | COMPLETED | PASS |
| Import duration (s) | 829.8 | **31.1** | **35.7** | ≤300 | **PASS** |
| Importer throughput (flows/s) | 1,808 | **48,292** | **41,968** | ≥5,000 | **PASS** |
| Time to first publication (s) | 2.5 | 4.3 | 4.3 | — | slightly higher |
| Peak importer memory (MiB) | 67 | 346 | 335 | — | higher (parallel workers) |
| Flows in database | — | 1,500,000 | 1,500,000 | 1,500,000 | PASS |
| Kafka-acknowledged | — | 1,500,000 | 1,500,000 | 1,500,000 | PASS |
| Rejected records | — | 0 | 0 | — | — |
| Publication errors | — | 0 | 0 | — | — |
| Valid run | — | true | true | — | — |

**Improvement: 23–27× faster than historical baseline; 8.4–9.6× faster than the 5,000 flows/s target.**

The historical baseline (1,808 flows/s) comes from the 2026-12-04 full-system campaign ([PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md), section 2), measured with the same host, harness and workload. In that campaign the single-process importer used one CPU core fully. The candidate figures come from this targeted importer verification. They are not a new full-system campaign, and they do not replace the historical system-level results.

The analysis and backend consumers finished later (406–457 s after import start) due to downstream bottlenecks — not an importer regression.

### PCAP Performance (synscan.pcapng, 2,011 packets, 2,002 flows)

| Version | Run 1 | Run 2 | Run 3 | Avg |
|---|---:|---:|---:|---:|
| Main baseline | 5,007 flows/s | 5,068 flows/s | 3,646 flows/s | ~4,900 |
| Candidate | 15,166 flows/s | 15,327 flows/s | 15,344 flows/s | **~15,280** |

PCAP performance improved ~3× due to the IP version cache and serialisation optimisations (PCAP aggregation stays single-process).

**Commands:**
```bash
# From worktree /tmp/netguard-verify
source scripts/system-test/env.sh
mkdir -p /tmp/netguard-capacity-work
.venv/bin/python scripts/system-test/importer_capacity.py /tmp/netguard-capacity-work test-results/importer-optimization
```

---

## 4. Functional and Integration Verification

### Importer Correctness

All existing correctness tests pass without modification. The `test_throughput.py` tests directly verify that parallel processing produces byte-for-byte identical output to serial processing across valid, duplicate, malformed and invalid inputs.

### Contract Compliance

All 11 contract tests pass. The fast-path contract validator is proven equivalent to full JSON Schema validation across 1,000+ variants including boundary and invalid values (`test_contract_fast_path_agrees_with_full_validation`).

No FlowEvent v1 contract violations in any benchmark run.

### Kafka Delivery

- All 1,500,000 flows delivered (run 1 and run 2)
- `enable.idempotence=True`, `acks=all` — strong delivery guarantee
- Key mode `dataset`: all flows of one import land on one Kafka partition in publication order
- Headers preserved: `netguard-flow-id`, `netguard-ingestion-id`, `netguard-source-type`, `netguard-dataset-id`, `netguard-sequence`

### Parallel Importers (NFR03)

```
PASS  all new flows.normalized messages validate against flow-event.v1
PASS  Kafka holds exactly A=24011 and B=23069 messages (by dataset header)
PASS  core_networkflow +47080 rows (= A+B delivered)
PASS  netguard-analysis lag on flows.normalized = 0
PASS  detections.created grew by 21734
PASS  all 21734 detections validate against detection-event.v1
PASS  core_detection +21734 rows
PASS  /api/flows/ count 47080 == db
PASS  /api/detections/ count 21734 == db
PASS  /flows shows 'Flow count: 47080'
PASS  /detections shows 'Server count: 21734'
== RESULT: PASSED
```

In this run the two datasets were hashed to different Kafka partitions. Key mode `dataset` does not guarantee this, because two dataset IDs can hash to the same partition. The run shows that internal importer parallelism does not prevent multiple concurrent instances. It says nothing about Analysis state isolation, which is not part of the importer.

### E2E Smoke Test

```
PASS  importer status COMPLETED
PASS  importer delivered 2002/2002 normalized flows
PASS  flows.normalized grew by 2002 messages
PASS  core_networkflow +2002 rows
PASS  analysis consumer group lag = 0
PASS  detections.created grew by 14 messages
PASS  all 14 messages validate against detection-event.v1
PASS  core_detection +14 rows
PASS  /api/flows/ count 2002 == db
PASS  /api/detections/ count 14 == db
PASS  14/14 Kafka detections found field-for-field in the API
PASS  /flows shows 'Flow count: 2002'
PASS  /detections shows 'Server count: 14'
RESULT: PASSED
```

**Test harness fix applied:** `scripts/e2e-smoke-test.sh` regex updated to handle the new `key=<mode>` field in the importer's Kafka output line. The candidate importer correctly outputs `key=dataset` as of this optimization.

---

## 5. Issue Assessment

### Issue #36 — Importer throughput (≥5,000 flows/s)

| | |
|---|---|
| Previous result | 1,808 flows/s, 829.8 s for 1,500,000 flows |
| Candidate run 1 | **48,292 flows/s**, 31.1 s for 1,500,000 flows |
| Candidate run 2 | **41,968 flows/s**, 35.7 s for 1,500,000 flows |
| Target | ≥5,000 flows/s |
| Verdict | **RESOLVED AND VERIFIED** |

Both runs exceed the target by >8×. 1,500,000 flows delivered to Kafka in 31–36 s (target ≤300 s). Reproducible. All flows published and persisted.

### Issue #11 — Flow ordering

The optimization changes the default Kafka key from `src_ip` to `dataset`. This keeps all flows of one import on a single Kafka partition, eliminating cross-partition reordering.

For the DS-07 capacity benchmark (JSONL, generated in time order):
```
flows.jsonl: flows=1500000 ending earlier than predecessor=0
  1 s window: wrong contents after 0 flows
 10 s window: wrong contents after 0 flows
 60 s window: wrong contents after 0 flows
EXIT: 0  (analysis-003-verify.py)
```

For PCAP imports (synscan.pcapng):
```
flows.jsonl: flows=2002 ending earlier than predecessor=3
  1 s window: wrong contents after 40 flows
 10 s window: wrong contents after 40 flows
EXIT: 1  (analysis-003-verify.py)
```

**Conclusion:** Key mode `dataset` partially addresses issue #11: the flows of one import go to one partition, so Kafka no longer reorders them across partitions. It does **not**:

- **guarantee chronological order within a PCAP dataset.** PCAP flows are still published when they close, not in end-time order, so the window contents remain wrong for PCAP inputs (above);
- **isolate Analysis state between datasets.** Partitioning decides only which partition a dataset uses. Several datasets can share a partition and an Analysis instance, and the Analysis keeps its windows and profiles in state that the key does not separate;
- **fix datasets whose input file is out of order.** The importer keeps the file's order.

The issue is **NOT RESOLVED** in the general case. It is PARTIALLY RESOLVED for JSONL datasets that are already in time order.

Issue #11 must remain open. The importer owner and the Analysis owner still have to choose a remedy. Options include bounded reordering in the importer, event-time windows with an allowed lateness in the Analysis, per-dataset state in the Analysis, or sorting in the importer where memory allows. This verification does not prescribe one.

---

## 6. Known Remaining Limitations

1. **Issue #11 open for PCAP**: PCAP flows published in flow-close order. Analysis windows may hold wrong flows for PCAP imports. Dataset keying does not isolate Analysis state.
2. **Higher memory**: parallel mode uses 335–346 MiB peak vs 67 MiB historical. The figure covers all worker processes but is sampled every 1–2 s, so it is a lower bound.
3. **Run 1 has no raw output file**: see section 3. Run 2 is the evidenced result.
4. **Time to first publication slightly higher**: 4.3 s vs 2.5 s historical, due to worker startup overhead for large files. For small files, the importer stays single-process and startup time is similar.
5. **NFR01 end-to-end not satisfied**: the system-level throughput is 3,276–3,338 flows/s end-to-end. The bottleneck is the Analysis and Backend consumers, not the importer. The importer component target is satisfied; overall NFR01 is not.
6. **PCAP aggregation not parallelised**: worker processes are used only for dataset files. PCAP aggregation runs in one process. This is documented in the developer's report.

---

## 7. Test Environment

| Item | Value |
|---|---|
| Host OS | Linux 6.18.58.1-microsoft-standard-WSL2 |
| Python | 3.14.4 |
| Docker Compose project | `netguard-systest` |
| Compose file | `compose.yaml` + `scripts/system-test/compose.isolated.yaml` |
| Kafka version | As in netguard-systest-kafka image |
| Candidate importer image | `netguard-systest-pcap-importer` rebuilt from `597a411` |
| Volumes | Isolated (`netguard-systest_*`), fresh stack per benchmark |
