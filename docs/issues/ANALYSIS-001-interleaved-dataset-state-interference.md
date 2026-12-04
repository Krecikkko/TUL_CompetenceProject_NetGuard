# ANALYSIS-001: Detection results change when flows from concurrent importers are interleaved

| | |
|---|---|
| Component | `modules/analysis` (detection engine) |
| Owner | analysis module developer |
| Found by | NFR03 parallel-importer integration test, 2026-12-02 ([docs/NFR03.md](../NFR03.md)) |
| Type | correctness defect in the module's internal state handling (not an integration-boundary defect) |
| Severity | Medium: the service keeps running and emits valid DetectionEvents, but with two concurrent importers the detections it emits differ from what the same data gives when processed alone |
| Status | **Open.** The fix from PR #14 was reverted on 2026-12-04, because the analysis module belongs to another area. GitHub issue #9. The current code behaves as described up to *Expected behaviour*. Reproduction without Docker: `modules/analysis/Tests/known_defects/DatasetIsolationTests.py` |

## Summary

The analysis service keeps **one global detection state** for everything it consumes from
`flows.normalized`. When two importer instances publish at the same time, flows from both
datasets reach that state interleaved and out of time order. The detections it emits are then
measurably different from processing each dataset on its own:

- 18 % fewer detections in total;
- some rule types appear that neither dataset produces on its own;
- some rule types more than double.

Processing the two datasets one after the other changes almost nothing (+1.4 %).

## Affected code

- `modules/analysis/Scripts/main.py:15-44`: one `FlowProcessor` and one `AlertCrafterLogic`
  instance handle every message from the consumer group `netguard-analysis`. No key,
  partition or dataset is used to separate state.
- `modules/analysis/Scripts/FlowMemory.py:9-14` (`FlowData`): global sliding-window queues
  (`flowQueues`), global traffic and payload aggregates (`flowPatternData`), the per-IP
  registry (`IPRegistry`) and the pattern-window bookkeeping.
- `modules/analysis/Scripts/FlowHandler.py`:
  - `ClassifyFlow` (line 22). Line 33 appends each flow to the window queues in **arrival**
    order. The loop at lines 41-56 evicts from the queue head by comparing each flow's
    `start_time` + window with the current flow's time. This assumes the input is sorted by
    time. Lines 25-31 and 126-131 drive the pattern windows and alert de-duplication from
    `currentFlowTime`.
  - `UpdateDetection` (line 153): updates per-IP counters, and the global statistics are
    shared across datasets.
- `modules/analysis/Scripts/AlertCrafter.py:11-23` (`SimplifiedAlertManager`): alert
  de-duplication per window, cleared by the time-based logic above.

## Why it happens

1. **Time order.** The window logic assumes that flows arrive in non-decreasing `start_time`.
   With two importers, consecutive messages alternate between datasets whose times differ by
   minutes (or years, with unrelated captures). Eviction, the pattern-window boundaries and
   de-duplication resets then fire at the wrong moments.
2. **Shared aggregates.** The "heavy traffic" and "big payloads" counters (`AvgPacketAmount`,
   `TotalPacketSize`) and their Z-score statistics add up flows from both datasets in the same
   window.
3. **Shared per-IP state.** If the datasets share IP addresses, their counters merge. They
   share addresses in this test, because the two halves come from the same network.

## Reproduction

Prerequisites: the stack is built and the test captures are prepared as described in
[docs/NFR03.md §2](../NFR03.md#2-test-datasets).

```bash
# 1. Run two concurrent importers through the real pipeline (isolated stack, see NFR03.md §3)
export COMPOSE_PROJECT_NAME=netguard-nfr03 KAFKA_HOST_PORT=19094 FRONTEND_URL=http://127.0.0.1:13000 \
       COMPOSE_FILE=compose.yaml:compose.override.yaml:scripts/compose.nfr03-isolated.yaml
docker compose up -d --build && docker compose --profile importer build pcap-importer
scripts/nfr03-parallel-importers.sh data/nfr03/bigFlows-part1.pcap data/nfr03/bigFlows-part2.pcap /tmp/nfr03-ev

# 2. Replay the exact published FlowEvents through the unmodified analysis code
docker run --rm -v "$PWD/scripts:/s:ro" -v /tmp/nfr03-ev:/ev:ro netguard-analysis \
  python /s/nfr03-analysis-replay.py /ev
```

The replay feeds the same 47,080 FlowEvents into a fresh `FlowProcessor` in four orders:

- A alone
- B alone
- A then B (sequential)
- interleaved: the partitions merged by producer time, approximating what the live consumer
  sees

It then compares the results with the detections the live service actually published.

## Evidence (final run, 2026-12-02 21:40 UTC)

Full output: [docs/evidence/nfr03-2026-12-02/analysis_replay.txt](../evidence/nfr03-2026-12-02/analysis_replay.txt)

| Rule / method / window | A and B each isolated | A then B sequential | Interleaved replay | **Live service** |
|---|---:|---:|---:|---:|
| Abnormal_Connection_Big_Payloads RULE 1s | 8,988 | 9,074 | 6,505 | 6,384 |
| Abnormal_Connection_Big_Payloads STATISTICAL 1s | 33 | 69 | 0 | 0 |
| Abnormal_Connection_Heavy_Traffic RULE 1s | 9,457 | 9,543 | 6,647 | 6,524 |
| Abnormal_Connection_Heavy_Traffic RULE 10s | **0** | **0** | 403 | **317** |
| DoS_Hulk RULE 1s | **0** | **0** | 53 | **55** |
| DoS_Slowloris RULE 1s | 468 | 481 | 1,254 | **1,218** |
| PORT_SCAN STATISTICAL 1s | 1,368 | 1,379 | 1,041 | 1,043 |
| PORT_SCAN STATISTICAL 60s | 73 | 78 | 44 | 51 |
| **Total** | **28,092** | **28,483** | **23,139** | **22,655** |

What the table shows:

- **Sequential ≈ isolated** (+1.4 %). The defect is specific to interleaving.
- **Live ≈ interleaved replay** (22,655 vs 23,139, with every row close). This shows the replay
  models what the deployed service did.
- **Live vs isolated:** −19 % in total. Two rule/window combinations that no dataset triggers
  on its own are emitted live (`Heavy_Traffic RULE 10s` 317, `DoS_Hulk RULE 1s` 55).
  `DoS_Slowloris RULE 1s` rises ×2.6.
- **Not deterministic:** two live runs on identical input gave 22,223 detections (first run,
  shared stack) and 22,655 (final run, isolated stack). The output depends on the exact
  interleaving.

## Expected behaviour (for the owner to decide)

Detections for a dataset should not depend on whether another dataset is processed at the
same time. Possible directions, which the integration team did not implement:

- partition the state by a stream or dataset key;
- tolerate or reorder out-of-order input within a bounded lateness;
- run one analysis instance per independent input.

Any of these is a change to the module's internal design and is left to its owner.

## Resolution (2026-12-02)

> **Historical: this solution is no longer in the code.** It was part of `main` from PR #14 until the rollback of 2026-12-04
> and can be read in commit `312de73`. It shows one possible approach, not the required one. All results below are for that version.

### Confirmed root cause

`main.py` created one `FlowProcessor` and one `AlertCrafterLogic` for every message. All
mutable analysis state was therefore shared between datasets: window queues, IP registry,
traffic and payload aggregates, Z-score statistics, pattern windows and alert
de-duplication. That covers causes 2 and 3 above. Cause 1 (time order) was the cross-dataset
part: one state saw two datasets' event times alternating.

### Correction

The service keeps one Kafka consumer, one producer and the same detection engine. It now
holds **one `FlowProcessor` + `AlertCrafterLogic` pair per dataset**:

- New `modules/analysis/Scripts/DatasetRouter.py`. It has `DatasetIdFromHeaders` (reads the
  existing header `netguard-dataset-id`) and a `DatasetRouter` that maps dataset id to
  `DatasetAnalysis`, which is the processor and alert crafter. `ClassifyFlow(dataset_id, flow)`
  returns the alerts of that flow.
- `kafkaReciever.py`: new `receive_with_dataset()` returns `(dataset_id, flow)`.
  `receive()` keeps its previous result.
- `main.py`: routes every flow through the router and publishes the returned alerts.

**Messages without the header** (or with an empty value) share one default state. This is
exactly the previous behaviour, so producers that do not set the header are unaffected.

**Lifecycle:** the state of a dataset that receives no flow for 15 minutes of processing time
is dropped (`DEFAULT_IDLE_TIMEOUT_SECONDS`; checked at most once a minute, also while no
messages arrive). An active import delivers flows continuously, so its state is not dropped
unless the import stalls for that long. A dataset id that appears again later starts a fresh state. The default (no-header) state is
never dropped. Creation and removal are logged (`print(..., flush=True)`).

**Isolation check:** `FlowProcessor` declares `flowFlags`, `markToCheck` and `flowData` at class
level, but `__init__` rebinds all three. Every dataclass uses `default_factory`, and
`AlertCrafterLogic` creates its de-duplication sets and queue per instance. A test walks both
objects' graphs, including class attributes that are not overridden, and finds 0 shared
mutable objects among about 1,870 per dataset. Two negative controls (a deliberately shared
`FlowData`, and instances without `__init__`) are detected. `Config` is shared on purpose: it
holds constant thresholds.

No change to Kafka topics, partitions, keys, contracts, detection algorithms, thresholds or
windows.

### Verification (re-run 2026-12-02 22:08 UTC, isolated project)

Replay of this run's published flows ([analysis_replay.txt](../evidence/analysis-fix-2026-12-02/analysis_replay.txt)):

| | A+B isolated | A→B sequential | Interleaved, `DatasetRouter` | Interleaved, legacy shared state | **Live (fixed service)** |
|---|---:|---:|---:|---:|---:|
| Total detections | 28,063 | 28,063 | 28,063 | 23,155 | **27,269** |
| `Heavy_Traffic RULE 10s` | 0 | 0 | 0 | 546 | **0** |
| `DoS_Hulk RULE 1s` | 0 | 0 | 0 | 63 | **0** |
| `DoS_Slowloris RULE 1s` | 468 | 468 | 468 | 1,043 | **458** |

- **Content equivalence:** each dataset's detections (every field except the creation
  `timestamp`) are **identical, in the same order**, alone, sequential and interleaved
  through the router. The legacy shared state differs in about 25,000 alerts per dataset.
- **Before → after, live:** −19 % vs isolated (22,655 vs 28,092), with two rule/window
  combinations that no dataset triggers alone → −2.8 % (27,269 vs 28,063), with no such
  combinations and every row close to the isolated replay.
- **Remaining live gap = ordering within a dataset, not interference.** Dataset A imported
  **alone** gave 13,725 detections live against 14,365 in the replay of its own published
  sequence (−4.5 %). Concurrently with B it gave 14,003 against 14,445 (−3.1 %)
  ([dataset-a-solo-vs-concurrent.txt](../evidence/analysis-fix-2026-12-02/dataset-a-solo-vs-concurrent.txt)).
  The replay merges the partitions by CreateTime, which only approximates the live fetch
  order. A dataset's result depends only on its own flow sequence. That sequence varies
  between runs across the 6 partitions, with or without a second importer.
- 13 regression tests in `Tests/DatasetIsolationTests.py`.

### Limitations of dataset state

- **Expiration after 15 minutes.** The timeout is processing time, not event time. State is kept
  only in memory, so restarting the service also clears it.
- **Re-importing the same dataset id before expiration** continues in the existing state: window
  contents, statistics and de-duplication of the first import are still there, so the second
  import's detections differ. On generated test data the first import gave 27 detections, an
  immediate re-import 67, and a re-import after expiration the same 27. The importer's default
  dataset id is derived from the file name and content, so importing an unchanged file again
  reuses its id. Waiting for expiration or passing a new `--dataset-id` avoids this.
- **Two importers using the same dataset id** share one state, as do all messages without the
  header.

### Unresolved: order within one dataset (ANALYSIS-003, not changed)

The window logic still assumes input in `start_time` order, and a single importer's stream
is not in that order (about 25 % of flows start earlier than their predecessor in
consumption order). The same flows of dataset A (21:40 run) in one state give
14,469 (consumption order), 4,136 (partition by partition) or 543 (sorted by `start_time`)
detections ([within-dataset-order-sensitivity.txt](../evidence/analysis-fix-2026-12-02/within-dataset-order-sensitivity.txt)).
This is independent of concurrent importers and was not needed to fix this issue. It is
tracked as its own GitHub issue, ANALYSIS-003. None of these counts is a ground truth.
