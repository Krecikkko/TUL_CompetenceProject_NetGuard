# NFR03 — Scalability: two concurrent PCAP importer instances

> **NFR03:** at least one processing component must support more than one instance.
>
> **Final verdict: PASS, with documented limitations (§6).** The existing `pcap-importer`
> component runs as two independent instances that actively process separate inputs at the
> same time. The output of both instances crosses every integration boundary down to the
> frontend. No application code, architecture, Compose service or contract was changed.
> The analysis module processes the interleaved data, but **its detection results are not
> correct for interleaved datasets**. That is a separate module issue
> ([ANALYSIS-001](issues/ANALYSIS-001-interleaved-dataset-state-interference.md)) and outside
> the scope of NFR03.
>
> **Update (2026-12-02, 22:08 UTC, branch `fix/analysis-state-and-ordering`, pending merge):**
> ANALYSIS-001 and ANALYSIS-002 are fixed in the analysis module and were re-verified end to end
> (§9). Both integration tests pass again. Detections of concurrent datasets now come from
> independent per-dataset state: no rule/window appears that the datasets do not trigger alone,
> and live is −2.8 % against isolated, where it was −19 %. Analysis results are
> still not fully reliable: they depend on input order within one dataset (§9.4), and other
> limitations remain (§9.5). Sections 1–8 are the original record and are kept as they were.
>
> **Update (2026-12-04): the fixes for ANALYSIS-001, -002 and -003 were reverted.** They were application changes outside the
> scope of the integration work. The three defects are open again, and §9 and §10 are historical. The application
> code is again the version tested in §1–8, but the NFR03 test was not repeated.

Final verification: 2026-12-02, 21:40 UTC, on an **isolated** Compose project
(`netguard-nfr03`), branch `feature/parallel-importers` (based on `main` @ 3242485). The
script exited with code 0 and printed `RESULT: PASSED`. Every assertion passed during that
execution.

## 1. Three separate results

| # | What was verified | Result | Evidence |
|---|---|---|---|
| 1 | **Concurrent importer operation.** Two importer instances actively process independent inputs at the same time. | **Verified** | §4.1: processing intervals overlap for 26.5 s of a 26.8 s union, both containers ≈100 % CPU throughout, both exit 0 |
| 2 | **End-to-end data transmission.** Output of both instances passes through Kafka, analysis, both backend consumers, PostgreSQL, the REST API and the frontend, with exact counts. | **Verified** | §4.2–4.5: 47,080 = 24,011 + 23,069 flows at every stage; 22,655 detections in Kafka = DB = API = frontend |
| 3 | **Correctness of analysis results for interleaved datasets.** | **Not correct** at the time. This was an existing analysis-module defect, not an NFR03 or integration failure. **After the fix (§9): no cross-dataset interference; the remaining live variation comes from order within a dataset.** | §5 and [ANALYSIS-001](issues/ANALYSIS-001-interleaved-dataset-state-interference.md): live detections are −19 % against processing each dataset alone, rule types appear that neither dataset triggers, and results vary between runs |

NFR03 concerns results 1 and 2, and both are verified. Result 3 limits what the system's
detections mean under concurrent input. It is reported to the analysis module owner and was
not changed.

## 2. Deployment configuration

### 2.1 Importer (unchanged)

The importer is the existing `pcap-importer` service in `compose.yaml`. It is a batch job
behind the `importer` profile, has no fixed `container_name` and no published ports, and holds
no shared state:

| Property | Value | Why two instances can run at once |
|---|---|---|
| Start | `docker compose --profile importer run` | each `run` creates its own container |
| Input | read-only bind mount per run (`-v <dir>:/data/...:ro`) | each instance gets its own dataset |
| Dataset id | `--dataset-id` CLI option | sent in Kafka header `netguard-dataset-id` and in provenance |
| Output volume | `ingestion_output` (shared) | each run writes to `/data/output/<ingestion_id>` (UUIDv4, via a `.partial` directory and an atomic rename); the shared catalogue `ingestions.jsonl` is append-only |
| Kafka | own idempotent producer per instance, `acks=all`, key `src_ip` | `flows.normalized` has 6 partitions; the broker accepts concurrent producers |

Downstream services, one instance each (unchanged): `analysis` (group `netguard-analysis`),
`backend-flow-consumer` (group `netguard-flow-consumer`) and `backend-detection-consumer`
(group `netguard-detection-consumer`).

### 2.2 Isolated test environment (test-only override, no architecture change)

[`scripts/compose.nfr03-isolated.yaml`](../scripts/compose.nfr03-isolated.yaml) lets the same
`compose.yaml` run as a second Compose project next to the normal stack. It changes
deployment parameters only:

- network name `netguard-nfr03-network`. This is needed because
  `infrastructure/kafka/compose.yaml` pins the name `netguard-network`; otherwise the service
  names `kafka` and `postgres` of both projects would collide on one network.
- host ports: backend 18000, frontend 13000, and Kafka 19094 via the existing
  `KAFKA_HOST_PORT` variable.

The project name gives it its own containers and volumes (`netguard-nfr03_postgres_data`,
`netguard-nfr03_kafka-data`, `netguard-nfr03_ingestion_output`). The final run therefore
started from an empty database and empty topics.

The normal `netguard` stack was untouched: before and after the run it held 53,105 flows and
22,239 detections with identical `flows.normalized` offsets
([main-stack-before.txt](evidence/nfr03-2026-12-02/main-stack-before.txt),
[main-stack-after.txt](evidence/nfr03-2026-12-02/main-stack-after.txt)).

## 3. Test data and procedure

### 3.1 Datasets

The repository's captures are too small: `synscan.pcapng` imports in about 1 s, so two
instances would not overlap in a meaningful way. We used the public tcpreplay sample capture
`bigFlows.pcap`, which is real recorded traffic and not simulated. It is split into two
disjoint halves at packet 395,808; the pcap records are copied byte for byte, and
`part1 + part2` (with the header of part2 removed) reproduces the original SHA-256.

```bash
mkdir -p data/nfr03 && cd data/nfr03          # data/nfr03/ is git-ignored
curl -fLO https://s3.amazonaws.com/tcpreplay-pcap-files/bigFlows.pcap
# sha256 2b630291cc848c79949e12a54edebe07d20f644747db28899ac4d568c42dc141
# 791,615 packets, 2013-02-26 22:02:35 .. 22:07:35 UTC
python3 - bigFlows.pcap 395808 <<'PY'
import sys
f = open(sys.argv[1], 'rb'); gh = f.read(24); cut = int(sys.argv[2])
outs = [open('bigFlows-part1.pcap', 'wb'), open('bigFlows-part2.pcap', 'wb')]
for o in outs: o.write(gh)
e = 'little' if gh[:4] == b'\xd4\xc3\xb2\xa1' else 'big'; n = 0
while (h := f.read(16)) and len(h) == 16:
    outs[0 if n < cut else 1].write(h + f.read(int.from_bytes(h[8:12], e))); n += 1
PY
cd ../..
# part1 sha256 654b384b64263f8ba13a249712591fc7b466be7e05e95ecf5e0f019ba6793295 (22:02:35 .. 22:04:55)
# part2 sha256 c6cfdd5a187a5ca9da5ccecf9bb6d400a73ac40e2c834b26180cdcf6dc95c0ad (22:04:55 .. 22:07:35)
```

The halves have disjoint time ranges. `core_networkflow` stores no dataset id, so the test
attributes DB rows to an importer by flow start time. In a shared (non-isolated) database,
the datasets must also not overlap the time ranges of existing rows.

### 3.2 Commands for the two instances

```bash
docker compose --profile importer run --rm --no-deps --name nfr03-importer-a \
  -v "$PWD/data/nfr03:/data/nfr03-nfr03-importer-a:ro" pcap-importer --log-format json \
  pcap /data/nfr03-nfr03-importer-a/bigFlows-part1.pcap --dataset-id nfr03-a --json &
docker compose --profile importer run --rm --no-deps --name nfr03-importer-b \
  -v "$PWD/data/nfr03:/data/nfr03-nfr03-importer-b:ro" pcap-importer --log-format json \
  pcap /data/nfr03-nfr03-importer-b/bigFlows-part2.pcap --dataset-id nfr03-b --json &
wait
```

### 3.3 Reproducible procedure (as executed for the final run)

```bash
export COMPOSE_PROJECT_NAME=netguard-nfr03 KAFKA_HOST_PORT=19094 FRONTEND_URL=http://127.0.0.1:13000 \
       COMPOSE_FILE=compose.yaml:compose.override.yaml:scripts/compose.nfr03-isolated.yaml
docker compose up -d --build
docker compose --profile importer build pcap-importer   # prebuild: the two runs must not race to build
scripts/nfr03-parallel-importers.sh data/nfr03/bigFlows-part1.pcap data/nfr03/bigFlows-part2.pcap <evidence-dir>
```

To run against the normal stack instead, leave the variables unset. The script is
non-destructive: it records the Kafka end offsets and DB row counts first and checks only the
deltas. Each run adds its flows and detections. Flow de-duplication is a deferred item, so
re-importing a capture adds the rows again.

The isolated stack can be stopped with `docker compose -p netguard-nfr03 stop`; this keeps its
volumes. Removing its volumes is a separate, deliberate decision.

## 4. Results of the final run (2026-12-02, isolated project `netguard-nfr03`)

Baseline: the DB held 0 flows and 0 detections, every topic offset was 0, every consumer-group
lag was 0, and the analysis container had started at 21:39:37Z with 0 restarts. Console
output: [console.txt](evidence/nfr03-2026-12-02/console.txt).

### 4.1 Concurrent importer operation

| Instance | Input | Packets | Flows normalised | Kafka delivered | started_at | completed_at | Duration | Exit |
|---|---|---:|---:|---:|---|---|---:|---:|
| A `nfr03-a` | bigFlows-part1.pcap | 395,808 | 24,011 | 24,011/24,011 | 21:40:11.082 | 21:40:37.890 | 26.8 s | 0 |
| B `nfr03-b` | bigFlows-part2.pcap | 395,807 | 23,069 | 23,069/23,069 | 21:40:11.070 | 21:40:37.621 | 26.6 s | 0 |

The processing intervals **overlap for 26.5 s of a 26.8 s union**. Both runs end with status
`COMPLETED_WITH_REJECTIONS`: packets were rejected (A 194, B 92, all
`UNSUPPORTED_IP_PROTOCOL`), and 0 flows were rejected.

Sampled timeline ([timeline.tsv](evidence/nfr03-2026-12-02/timeline.tsv)):

| UTC | A running | B running | A CPU | B CPU | flows.normalized total |
|---|---|---|---:|---:|---:|
| 21:40:11.5 | true | true | 99.7 % | 99.1 % | 0 |
| 21:40:15.7 | true | true | 100.9 % | 101.0 % | 7,554 |
| 21:40:19.8 | true | true | 101.5 % | 101.6 % | 15,082 |
| 21:40:24.3 | true | true | 101.3 % | 101.6 % | 22,946 |
| 21:40:29.8 | true | true | 104.3 % | 103.5 % | 41,276 |
| 21:40:36.7 | true | true | 104.8 % | 104.4 % | 47,080 |

Both containers were CPU-bound together for the whole run, so this was two actively processing
instances and not just two started containers.

### 4.2 Kafka `flows.normalized`

Details: [kafka_flows_summary.txt](evidence/nfr03-2026-12-02/kafka_flows_summary.txt).

- The topic grew by **47,080 = 24,011 (A) + 23,069 (B)** messages.
- By header `netguard-dataset-id`: `nfr03-a` 24,011 and `nfr03-b` 23,069. These match the
  importer reports exactly.
- 0 messages fail validation against `flow-event.v1.schema.json`.
- Producer CreateTime: A 21:40:15.7–21:40:37.9 and B 21:40:15.4–21:40:37.6, so both published
  over the same period.
- The two datasets are interleaved in every partition, with 753–925 switches between A and B
  per partition in offset order.

### 4.3 Backend flow persistence

- `core_networkflow` grew by **+47,080** rows.
  - Rows in A's start-time range (22:02:35.953172–22:04:55.317138): **24,011**.
  - Rows in B's range (22:04:55.317601–22:07:35.944865): **23,069**.
- Flow-consumer lag is 0, and its log shows no invalid-message or database errors.

### 4.4 Analysis and detections

- `netguard-analysis` lag is 0. It is the same container (same StartedAt, 0 restarts).
- `detections.created` grew by **22,655**, and all of them are valid `detection-event.v1`.
- Detections were triggered by flows from **both** datasets (flow time =
  `window_start + duration_seconds`): 10,514 with A-range times and 12,141 with B-range times.
- `core_detection` grew by **+22,655** rows, equal to the Kafka message count. The detection
  consumer logged 0 errors, and its "Saved N detections" batches total 22,655
  ([extract](evidence/nfr03-2026-12-02/backend-detection-consumer.extract.log.txt)).

### 4.5 REST API and frontend

- Through the frontend nginx proxy, `/api/flows/` returns count 47,080 and `/api/detections/`
  returns 22,655. Both equal the DB counts.
- Headless Chrome shows "Flow count: 47080" on `/flows` and "Server count: 22655" on
  `/detections`.

### 4.6 History

An earlier run on the shared `netguard` stack (21:26 UTC) had the same flow counts and 22,223
detections. Its 4 FAILs came from a bug in the test script: it read `dataset_id` from the
wrong key of the importer report. The script was fixed (`report.source.dataset_id`), and the
final run above executed the corrected script with every assertion passing live. The data from
that earlier run remains in the normal stack's database (53,105 flows and 22,239 detections in
total).

## 5. Analysis module findings (reported to the module owner, not changed)

| Issue | What | Depends on concurrent importers? | Observed live? |
|---|---|---|---|
| [ANALYSIS-001](issues/ANALYSIS-001-interleaved-dataset-state-interference.md) | One global, time-ordered detection state. Interleaved datasets change the results: live 22,655 detections vs 28,092 for each dataset processed alone (−19 %); `Heavy_Traffic RULE 10s` (317) and `DoS_Hulk RULE 1s` (55) are emitted although neither dataset triggers them alone; `DoS_Slowloris RULE 1s` is ×2.6; and the result varies between runs (22,223 vs 22,655). Sequential processing is ≈ isolated (+1.4 %). | **Yes** | Yes. Both live runs show it. |
| [ANALYSIS-002](issues/ANALYSIS-002-order-dependent-keyerror.md) | `KeyError` at `FlowHandler.py:61` for some input orderings (registry entry of the current IP deleted during eviction). `main.py` has no exception handling and the `analysis` service has no `restart:` policy, so the engine would stop. Reproduces with dataset B **alone** in consumption order; 0 errors when sorted by time. | **No.** Any unsorted input can trigger it, including a single importer. | No. Reproduced offline from the real Kafka data. |

Both issues were reproduced by replaying the exact published FlowEvents through the
**unmodified** analysis code in its own image, using
[`scripts/nfr03-analysis-replay.py`](../scripts/nfr03-analysis-replay.py) and
[`scripts/nfr03-analysis-keyerror.py`](../scripts/nfr03-analysis-keyerror.py). The
interleaved replay reproduces the live result (23,139 vs 22,655, and every rule row is close),
which validates the method.

## 6. Final verdict and limitations

**NFR03: PASS.** The `pcap-importer` processing component supports more than one instance.
Two instances processed independent inputs concurrently, and their complete output was
transmitted and persisted end to end. This was achieved with the existing implementation and
deployment configuration only.

Limitations of this verdict:

1. **Only the importer is scaled.** `analysis`, `backend-flow-consumer` and
   `backend-detection-consumer` remain single instances. Their throughput kept up with two
   importers (all lags returned to 0), but no claim is made about running them as more than
   one instance.
2. **Detection correctness under concurrent input is not given**
   ([ANALYSIS-001](issues/ANALYSIS-001-interleaved-dataset-state-interference.md)).
   Concurrent importers are verified for transport and persistence, but the detections derived
   from interleaved datasets differ from per-dataset results and are not reproducible between
   runs. *Update: the interference is fixed (§9). Live results still vary somewhat between runs
   because of the order within each dataset (§9.4), with or without concurrent importers.*
3. **Latent availability risk in analysis**
   ([ANALYSIS-002](issues/ANALYSIS-002-order-dependent-keyerror.md)). This is independent of
   NFR03, but more input disorder does not make it less likely. *Update: the cause is fixed
   (§9). `main.py` still has no handler for other unexpected exceptions, and `analysis` still has
   no restart policy.*
4. **No dataset identity downstream.** The dataset id exists only in Kafka headers and importer
   provenance; it is not in the DB, the DetectionEvent or the API. Per-importer attribution in
   this test relies on time-disjoint datasets.
5. **Test data:** two halves of one real capture, from the same network with shared IP
   addresses. Splitting turns flows that span the cut into two partial flows (47,080 flows vs
   42,755 for the unsplit capture). Throughput was not measured or optimised.
6. **No flow de-duplication:** re-running an import inserts duplicate rows. This is a known
   deferred item.
7. **Weak analysis log check:** `analysis` writes with `print()` and Python output buffering is
   not disabled, so its log was empty. The "no analysis errors" check therefore relies on lag 0,
   the same container and 0 restarts, not on log content. *Update: the analysis service now
   logs dataset-state creation and removal with `flush=True`, so its log is no longer empty.
   Other `print()` output is still buffered.*

## 7. Outlook: NFR04 (not tested)

The setup can be reused. The two importer instances share no state and do not coordinate, so
stopping one (`docker stop nfr03-importer-a`) should leave the other publishing, and the
consumers do not depend on a specific producer. Things to expect:

- A stopped importer cannot resume. Flows it already published stay, and its output stays in a
  `.partial` directory.
- Re-running it publishes duplicates.
- The single `analysis` instance is itself a resilience concern (ANALYSIS-002).

## 8. Artifacts

| Path | Content |
|---|---|
| `scripts/nfr03-parallel-importers.sh` | test harness (non-destructive, delta-based) |
| `scripts/compose.nfr03-isolated.yaml` | test-only Compose override for the isolated project |
| `scripts/nfr03-analysis-replay.py`, `scripts/nfr03-analysis-keyerror.py` | offline replay tools for ANALYSIS-001/002. The results in §9 were made with the versions in commit `312de73` |
| `docs/evidence/nfr03-2026-12-02/` | final-run evidence (summaries, reports, logs, replay outputs); ≈100 KB |
| `docs/evidence/analysis-fix-2026-12-02/` | re-verification after the analysis fixes (§9); ≈140 KB |
| `docs/issues/ANALYSIS-001-…md`, `docs/issues/ANALYSIS-002-…md` | issues for the analysis module owner, with a resolution section each |
| `.gitignore` | `data/nfr03/` (≈740 MB of captures, never committed) |

Not committed: the PCAP files, the full Kafka dumps (`kafka_flows.tsv` 19 MB,
`kafka_detections.jsonl` 10 MB), the API JSON dumps and the full detection-consumer log.
Regenerate them with §3.3.

## 9. Historical: re-verification after the analysis fixes (2026-12-02, 22:08 UTC)

> The fixes were reverted on 2026-12-04. "Resolved" in this section refers to commit `312de73`.

Branch `fix/analysis-state-and-ordering` (base 25ae575). The analysis image was rebuilt and
run on the same isolated project `netguard-nfr03`; its earlier data was kept and every check is
delta-based. The normal stack was identical before and after. Evidence:
[docs/evidence/analysis-fix-2026-12-02/](evidence/analysis-fix-2026-12-02/).

### 9.1 Changes (analysis module only)

- **ANALYSIS-002:** the IP profile carries a reference count of the window-queue entries that
  use it, and is removed only when that count is 0
  ([resolution](issues/ANALYSIS-002-order-dependent-keyerror.md#resolution-2026-12-02)).
- **ANALYSIS-001:** there is one `FlowProcessor` + `AlertCrafterLogic` per dataset, selected by
  the existing header `netguard-dataset-id`. Messages without it share one default state, which
  is the previous behaviour. An idle dataset's state is dropped after 15 min
  ([resolution](issues/ANALYSIS-001-interleaved-dataset-state-interference.md#resolution-2026-12-02)).

### 9.2 Integration tests

| Test | Before fixes | After fixes |
|---|---|---|
| `scripts/e2e-smoke-test.sh` (synscan, 1 importer) | PASSED | **PASSED**: 2,002 flows; 13 detections in Kafka = DB = API = frontend |
| `scripts/nfr03-parallel-importers.sh` | PASSED: 47,080 flows; 22,655 detections | **PASSED**, exit 0: overlap 25.6 s of 27.0 s; 47,080 = 24,011 + 23,069 flows at every stage; 27,269 detections in Kafka = DB = API = frontend; analysis lag 0, no restart, no errors logged |

Unit tests: 19 → 39 test methods. The same 16 older test methods fail before and after, and all 20
new ones pass ([explanation of the counts](evidence/analysis-fix-2026-12-02/README.md#reading-the-unit-test-counts)).

### 9.3 Detection results (replay of the run's published flows, plus live)

| | Isolated A+B | Interleaved, router | Legacy shared state | Live |
|---|---:|---:|---:|---:|
| Before (21:40 run) | 28,092 | — | 23,139 | 22,655 |
| After (22:08 run) | 28,063 | 28,063, identical content per dataset | 23,155 | 27,269 |

Rule/window combinations that no dataset triggers alone: 317 + 55 live before, 0 after.

### 9.4 Unresolved: order within one dataset (ANALYSIS-003)

The window logic still assumes `start_time` order, which a single importer's stream does not
provide. As a result, the live output differs from any offline replay and varies between
runs:

- dataset A alone: live 13,725 vs replay 14,365;
- dataset A concurrent with B: live 14,003 vs replay 14,445;
- dataset A, one state, the same flows in three orders: 14,469 (consumption), 4,136 (partition by
  partition), 543 (sorted by `start_time`). None of these is a ground truth.

This is a pre-existing property that is independent of concurrency. It is tracked as ANALYSIS-003
and was not changed.

### 9.5 Status overview

| Topic | Status |
|---|---|
| IP profile removed while still in use (`KeyError`, ANALYSIS-002) | **Resolved** |
| Interference between datasets with different ids (ANALYSIS-001) | **Resolved** |
| Results depend on flow order within a dataset (ANALYSIS-003) | **Unresolved** |
| Dataset state expires after 15 min without flows (processing time) | By design: later flows of that dataset start a fresh state |
| Same dataset id imported again before expiration | **Limitation:** continues in the old state, so detections differ from the first import ([details](issues/ANALYSIS-001-interleaved-dataset-state-interference.md#limitations-of-dataset-state)) |
| Messages without a dataset id, or importers sharing one id | **Limitation:** they share one state |
| Other unexpected exceptions stop `analysis`, which has no restart policy | Not addressed |
| Dataset id missing from DetectionEvent, DB and API | Not addressed |
| 16 older analysis unit tests fail | Not addressed |

## 10. Historical: flow ordering (ANALYSIS-003, 2026-12-03)

> This change was reverted on 2026-12-04. The Kafka key is `src_ip` again, and flows are published when they close.

The order problem in §9.4 is now addressed in the importer: flows are published by end time, and the
Kafka key is the dataset id instead of `src_ip` (§2.1 describes the earlier state). Each importer still
runs independently. One dataset now uses one partition, so two datasets use at most two of the six.

The NFR03 test was repeated on the real stack with this change (2026-12-03) and passed in both runs.
The results in §4 and §9 are for the earlier importer. Results and limitations:
[ANALYSIS-003](issues/ANALYSIS-003-flow-ordering.md).
