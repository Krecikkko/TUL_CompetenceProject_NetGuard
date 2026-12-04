# ANALYSIS-003: Detection results depend on flow ordering within a dataset

| | |
|---|---|
| GitHub issue | #11 |
| Responsible | Analysis and Importer, with DevOps for the Kafka integration |
| Status | **Open.** The fix from PR #15 was reverted on 2026-12-04 |

## Root cause

The analysis windows expire flows by **end time** (`start_time + duration_ms`), and only from the head
of a queue. This works only if flows arrive in end-time order. They do not, for two reasons:

- The importer publishes flows in the order in which it closes them.
- The Kafka key is `src_ip`, which spreads each dataset over all six partitions. Kafka keeps the order only
  within a partition.

As a result, the windows hold the wrong flows.

## Expected behaviour

- Each time window holds the flows that belong to it.
- Equivalent input gives the same detections.
- NFR01, NFR02 and the supported scaling remain possible.

How to reach this is up to the responsible areas. To reproduce the defect, import a capture with `--no-kafka` and run
`python scripts/analysis-003-verify.py <output-dir>/ing-*`. It exits with 1 while flows arrive in the wrong order.

## Historical solution (reverted)

> Everything from here on describes commit `e0e30ee` (PR #15), which is **no longer in the code**.
> "After", "verified" and the performance numbers refer to that version.

Why it was reverted: the importer and the analysis module belong to other areas, and the solution had a price. It held the complete
dataset in memory, delayed the first flow until everything was read, and tied each dataset to one Kafka partition, so one
dataset could not be spread over several analysis instances. Whether it caused NFR01 to fail was never measured.

1. The importer reads the whole input, then sorts its flows by end time before validating, writing
   and publishing them (`_event_order` in `pipeline.py`). This applies to PCAP, CSV and JSON-lines.
2. Flows with the same end time are ordered by start time, then by the content of the flow. The input
   order does not matter.
3. The Kafka key is the dataset ID, so a dataset stays on one partition, in order. Messages without a
   dataset ID still use `src_ip`.

Detection algorithms, thresholds and classification were not changed.

## Before and after

| | Before | After |
|---|---|---|
| Importer output (`bigFlows-part1`): flows that end earlier than the flow before them | 4,968 of 24,011 | 0 |
| Same output: wrong window contents (1 / 10 / 60 s) | 384 / 370 / 283 of 481 flows checked | 0 of 24,011, all checked |
| Real stack, two importers: partitions per dataset | 6 | 1 |
| Real stack, two importers: detections (part 1 / part 2) | 13,709 / 12,943 | 2,857 / 2,989 |

The detection counts are not acceptance targets. The lower counts are not proven to be the correct ones.

## What is verified and what is not

| | Status | Basis |
|---|---|---|
| Event ordering | **Verified** | Order in which the live analysis service processed the flows |
| Window contents | **Verified** | Replay through the unmodified analysis code, checked after every flow, including the flows in the order of the two parallel runs |
| Detection reproducibility | **Verified** | Same detections, in the same order, in single, parallel and same-partition runs |
| End-to-end data transmission | **Verified**: by count in all runs, field by field only for the 13 detections of the smoke test | Kafka, PostgreSQL, REST API, frontend |
| Detection accuracy against ground truth | **Not verified** | There is no ground truth for this data |
| NFR01 and NFR02 | **Not verified** | No formal test was run |

Repeatable detections are not proven correct detections.

## Real-stack verification

Seven runs, each in a new Compose project with empty volumes and a real Kafka broker
(`flows.normalized` has six partitions). The unmodified analysis service ran under a recorder that logs every
flow as the service processes it. The recorder and its Compose override are used only for this test.

| Run | Result |
|---|---|
| Single importer, smoke test (`synscan`) | passed |
| Single importer, `bigFlows-part1` and `-part2` in separate runs | passed; reference for the detections |
| Two importers at the same time (NFR03 test), twice | passed; detections identical to the single runs, in the same order |
| Two importers, both datasets on one partition | passed; detections identical to the single runs, in the same order |
| Two importers, importer from before this change | the order check **fails**, as expected |

- **Order:** each dataset used one partition. End times never decreased, and flows with equal end times
  followed the tie-break (23 and 17 neighbouring pairs).
- **Concurrency:** the importers overlapped for 15 to 16 s, and published at the same time for 7 to 9 s. The
  analysis service switched between the datasets 679 to 843 times per run.
- **Transmission:** in every run, the numbers of flows and detections in PostgreSQL, the REST API and the
  frontend matched. No service restarted. Only the smoke test also compared the content: all 13 detections in
  the API matched Kafka field by field. The larger runs compared counts only.
- **Earlier fixes:** the ANALYSIS-001 and -002 tools found no interference between datasets and no `KeyError`.

Evidence: [docs/evidence/analysis-003-2026-12-03/](../evidence/analysis-003-2026-12-03/).

## Unit tests

| Suite | Result |
|---|---|
| Importer | 211 passed |
| Analysis | 23 of 39 test methods pass. The other 16 already failed before this change, with the same failing subtests, so there are no new failures ([explanation](../evidence/analysis-fix-2026-12-02/README.md#reading-the-unit-test-counts)) |

## Preliminary performance

One machine, few runs, `bigFlows-part1` and `-part2` (24,011 and 23,069 flows). These numbers are **not**
evidence for NFR01 or NFR02.

| | One importer | Two importers |
|---|---|---|
| First flow published after | 6.6 to 6.7 s | 7.6 to 8.0 s |
| Import duration | 13.8 to 14.5 s | 14.9 to 16.8 s |
| Importer peak memory (RSS) | 68 MB | 68 to 69 MB |
| Analysis throughput | 3,000 to 3,300 flows/s | 3,700 to 4,100 flows/s |
| Detection latency from publication of the flow, **median** | 0.02 s | 1.7 to 2.2 s |
| Detection latency from publication of the flow, **p95** | 0.02 to 0.03 s | 3.3 to 3.9 s |
| Detection latency from import start, **median** | 10.4 to 10.6 s | 13.4 to 14.0 s |
| Detection latency from import start, **p95** | 13.4 to 14.1 s | 18.1 to 19.7 s |

With the old importer, two importers published their first flow after 3.2 to 3.6 s and used 57 MB. With two
importers, the analysis service falls behind while they publish, which is what the higher latency shows.

A larger dataset (240,110 JSON-lines records) used 324 MB at its peak, against 44 MB before.

## Limitations

- **Later first publication:** nothing is published until the whole input has been read and sorted.
- **More memory:** all flows of one input are held in memory, about 0.5 KB per flow for PCAP and
  1.2 KB per record for CSV/JSON-lines. `max_active_flows` no longer bounds the total.
- **Failure while reading:** nothing is published and no flow is written. Before, a part of the input
  could already have been published.
- **One partition per dataset:** a single dataset cannot be spread over several analysis workers.
- **Shared dataset IDs:** the order holds within one import. Two importers that use one dataset ID at
  the same time are interleaved, and they also share one analysis state.

Separate defects, not part of this fix:

- Importing a dataset again while its analysis state is active: ANALYSIS-004, GitHub issue #12.
- The reported window of a detection can differ from the evaluated one: [ANALYSIS-005](ANALYSIS-005-detection-window-timestamps.md).
- An extreme `duration_ms` stops the analysis service: [ANALYSIS-006](ANALYSIS-006-extreme-duration-exception.md).

## Repeating the test

This needs commit `119b7b1`; the recorder and the order check use code that was removed later. It repeats the parallel run and the order check. Use a new project name for each run. The complete script is
[`real-stack-runner.sh.txt`](../evidence/analysis-003-2026-12-03/real-stack-runner.sh.txt).

```bash
export COMPOSE_PROJECT_NAME=netguard-a003-x KAFKA_HOST_PORT=19094 FRONTEND_URL=http://127.0.0.1:13000 \
       COMPOSE_FILE=compose.yaml:compose.override.yaml:scripts/compose.nfr03-isolated.yaml:scripts/compose.analysis-003-recorder.yaml
docker compose up -d --build && docker compose --profile importer build pcap-importer
scripts/nfr03-parallel-importers.sh data/nfr03/bigFlows-part1.pcap data/nfr03/bigFlows-part2.pcap <dir>
docker compose cp analysis:/tmp/consumption.jsonl <dir>/
docker compose exec -T kafka /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server kafka:9092 \
  --topic detections.created --from-beginning --property print.timestamp=true --timeout-ms 15000 > <dir>/detections.tsv
docker run --rm -v "$PWD/scripts:/s:ro" -v "<dir>:/run:ro" --entrypoint python \
  netguard-a003-x-pcap-importer /s/analysis-003-live-check.py /run
docker compose down   # keeps the volumes
```

To put both datasets on one partition, use the dataset IDs `nfr03-e` and `nfr03-f`.
