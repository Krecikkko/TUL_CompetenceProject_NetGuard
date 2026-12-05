# Several importers and several analysis instances: findings for the analysis module

Scope: GitHub issue "When 5,100 flows/s arrive, one analysis instance processes
2,248 flows/s" (TC-021, TC-022) and the related issues #9 (ANALYSIS-001) and
#11 (ANALYSIS-003). This document lists what was found, what the importer now
does, and what has to change in `modules/analysis`. The analysis module itself
was not changed.

## 1. What the importer sends now

| | Before | Now |
|---|---|---|
| Kafka key | `src_ip` | dataset ID (`--kafka-key dataset`, default). `src_ip` and `conversation` can be selected |
| Headers | flow ID, ingestion ID, source type, dataset ID | the same, plus `netguard-sequence` |
| Payload | FlowEvent v1 | unchanged, byte-identical to `flows.jsonl` |
| Producer | idempotent, `acks=all`, `linger.ms=20` | the same, plus lz4 compression and larger batches |

`netguard-sequence` is the 1-based position of the message among the messages
of its ingestion (`netguard-ingestion-id`), without gaps, in publication order.

With the dataset key, Kafka keeps the importer's publication order for the
whole dataset, because the dataset uses one partition.

## 2. Measurements

Broker: Kafka 3.9.0, topic with 6 partitions. Data: the dataset shape of
`scripts/system-test/importer_capacity.py`, first 100,000 flows. Messages per
partition:

| Key | P0 | P1 | P2 | P3 | P4 | P5 | Largest share |
|---|---:|---:|---:|---:|---:|---:|---:|
| `src_ip` | 8,133 | 8,412 | 8,538 | 8,166 | 8,382 | **58,369** | **58 %** |
| `conversation` | 16,388 | 15,872 | 16,926 | 16,782 | 16,278 | 17,754 | 18 % |
| `dataset` | 0 | 0 | 0 | 100,000 | 0 | 0 | 100 % (one dataset) |

The 58 % from TC-021/TC-022 is reproduced exactly: every response of the
monitored server (`127.1.1.1`) has the same source address, so half of all flows
share one key, and that partition also gets its sixth of the client flows
(50 % + 50 % / 6 ≈ 58 %).

## 3. Why the analysis output is wrong with several importers or instances

1. **One global state for everything consumed** (`main.py`: one
   `FlowProcessor`, one `AlertCrafterLogic`). Flows of concurrent imports are
   mixed into the same window queues, per-IP registry, traffic and payload
   aggregates, Z-score statistics and de-duplication sets (ANALYSIS-001).
2. **Window eviction assumes time order** (`FlowHandler.ClassifyFlow`, eviction
   only from the queue head). Two datasets alternating in one stream make the
   time jump back and forth, so eviction, pattern windows and de-duplication
   resets fire at the wrong time (ANALYSIS-001 cause 1, ANALYSIS-003).
3. **With the `src_ip` key a dataset is split over all partitions.** Several
   instances in the group `netguard-analysis` each get some partitions, so each
   sees only part of a dataset: totals (`AvgPacketAmount`, `TotalPacketSize`),
   statistics and per-client profiles are incomplete. The client's own flows and
   the server's responses to it (`dst_ip` = client, used by `UpdateDetection`)
   are on different partitions, so even one client's profile is split. Across
   partitions there is no order at all.
4. **Hot partition** (§2): one consumer gets 58 % of the flows and falls behind,
   while the other consumers are idle. This also limits the flow storage
   consumers (4,082 flows/s with six consumers in the issue).
5. **One commit request per flow, before processing** (`kafkaReciever.receive`
   commits right after decoding). This is one broker request per message, and
   a crash between commit and `ClassifyFlow` loses that flow's contribution
   (at-most-once).

Items 3 and 4 were caused by the key the importer used; they are removed by
the dataset key. Items 1, 2 and 5 are inside the analysis module.

## 4. Required changes in the analysis module

### 4.1 Keep state per import (needed for correctness)

The dataset key puts each import on one partition, but several imports can
still land on the same partition (6 partitions, hash of the key), and one
instance usually owns several partitions. An instance therefore still sees
several imports interleaved.

- Keep one `FlowProcessor` + `AlertCrafterLogic` pair per stream and route each
  message by its headers. Use `netguard-ingestion-id` as the stream identity
  (unique per run). `netguard-dataset-id` alone is not enough: two imports of
  the same file get the same default dataset ID, and a re-import would continue
  the old state (ANALYSIS-004, #12).
- Messages without the headers keep the current shared default state.
- Drop the state of a stream that has been idle for a configurable time, and
  on partition revocation (`on_revoke`) for the streams of that partition.

### 4.2 Use the sequence header

- Per ingestion ID, `netguard-sequence` must increase by exactly 1. A smaller
  or equal value is a redelivery (skip it); a gap means lost or reordered
  messages (log it).
- This makes processing idempotent after a restart, which is needed once
  commits are moved after processing (§4.4).

### 4.3 Window order (ANALYSIS-003)

Within one partition the order is the importer's publication order. For a
capture that is the order in which flows close, not `start_time` order, and a
dataset file is published in file order. The window logic must not depend on
this:

- evict by end time (`start_time + duration_ms`) with a min-heap per window
  instead of the queue head, or
- keep a reorder buffer per stream with a bounded lateness and release flows in
  end-time order (`netguard-sequence` as tie-break).

### 4.4 Single-instance throughput (needed for NFR01 per dataset)

One dataset is processed by one instance (all its flows are on one partition).
NFR01 for one dataset therefore needs **one instance ≥ 5,000 flows/s**; it is
2,248 flows/s now. Several instances scale only across datasets. Changes in the
order of expected effect:

- **Commits**: `enable.auto.commit=true` with `enable.auto.offset.store=false`,
  and `store_offsets(msg)` after `ClassifyFlow` and alert publication. This
  removes the per-flow commit request and gives at-least-once delivery
  (duplicates are recognised with §4.2).
- **Batch consumption**: `consumer.consume(num_messages=500, timeout=...)`
  instead of `poll()` per message.
- **Timestamp parsing**: `FlowHandler` parses `start_time` again for every
  queue-head comparison in the eviction loop (`TimeUtils.parse` per window per
  flow). Parse once per flow and keep the end time as a number
  (e.g. epoch microseconds) in the queued object.
- `main.py`: `alert_crafter.alertQueue.count != 0` compares a method with 0 and
  is always true; use `if alert_crafter.alertQueue:`.
- Profile with the dataset of `importer_capacity.py` replayed from Kafka
  (`cProfile`), then repeat TC-021/TC-022.

### 4.5 If one dataset has to be spread over several instances

This is only possible with a different design, because some detections use
totals over all flows of the dataset:

- per-client detections (port scan, slowloris, Hulk, brute force: `IPRegistry`)
  can be split by client. The importer supports this with
  `--kafka-key conversation`: both directions of a host pair share a key, so
  each client's flows and the server's responses to it are on one partition
  (for traffic to one monitored server, the pair identifies the client), and
  the partitions are balanced (§2);
- dataset totals (`AvgPacketAmount`, `TotalPacketSize`, their Z-scores,
  `AvgFlowPerS`) must then be computed in a separate stage that merges the
  per-instance counts per window (for example a second topic with partial
  aggregates keyed by dataset ID).

Without that stage, `conversation` (like `src_ip`) gives wrong totals with more
than one instance. Until then, use the default `dataset` key.

## 5. Operating rules until the changes are made

- Run one analysis instance per independent stream, or one instance in total.
- Give every concurrent import its own `--dataset-id`.
- Keep `--kafka-key dataset` (the default).

## 6. Other code that reads the key

These files outside the importer assume the key is `src_ip`. They keep working
with `--kafka-key src_ip`. With the default key they need an update:

| File | Assumption | Update |
|---|---|---|
| `scripts/system-test/importer_capacity.py`, `published_at()` | `m.key()` is the source address of the probe scan | read `src_ip` from the message value |
| `scripts/system-test/lib.py`, `publish()` | publishes "the way the importer does" with key `src_ip` | use the dataset ID as key, add `netguard-sequence` |
| `examples/kafka/common.py`, `kafka_key()`; `docs/NetGuard_Kafka_Integration_Guide_EN.md` | proposed key `src_ip` for `flows.normalized` | document the dataset key |

## 7. Checks for the analysis owner

| Check | Expected |
|---|---|
| `modules/analysis/Tests/known_defects/DatasetIsolationTests.py` | passes after §4.1 |
| `scripts/analysis-003-verify.py` on an import | passes after §4.3 |
| TC-021/TC-022 (one dataset, 5,100 flows/s) | one instance ≥ 5,000 flows/s, detection within 3 s, after §4.4 |
| Several importers (`scripts/nfr03-parallel-importers.sh`) with several instances | detections per dataset equal to the single-import run |
