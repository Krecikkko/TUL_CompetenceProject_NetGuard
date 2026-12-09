# ANALYSIS-002: Order-dependent `KeyError` in `FlowHandler.ClassifyFlow` can stop the detection engine

| | |
|---|---|
| Component | `modules/analysis` (detection engine) |
| Owner | analysis module developer |
| Found by | NFR03 integration test, offline replay of real Kafka data, 2026-12-02 ([docs/NFR03.md](../NFR03.md)) |
| Type | robustness defect in internal state handling. It **does not depend on concurrent importers**: it reproduces with a single dataset. |
| Severity | High if triggered live: an unhandled exception ends the service's main loop, and the service has no restart policy |
| Status | **Open.** The fix from PR #14 was reverted on 2026-12-04, because the analysis module belongs to another area. GitHub issue #10. The current code behaves as described up to *Evidence*. Reproduction without Docker: `modules/analysis/Tests/known_defects/ProfileLifecycleTests.py` (removed in Phase 2: at `46dbbec` the recorded input no longer raises; it is kept as the regression test `modules/analysis/Tests/ProfileRegressionTests.py`, and the tests of the old sliding-window design no longer apply) |

## Summary

For some input orderings, `ClassifyFlow` deletes a source IP's registry entry while it is
processing a flow from that same IP. Immediately afterwards it looks the entry up again and
raises `KeyError`.

The trigger depends on the **order of the input stream as a whole**. The failing flow itself
is not late: its `start_time` is later than every flow seen before it. With the same flows
sorted by `start_time`, the error does not occur.

## Affected code

- `modules/analysis/Scripts/FlowHandler.py`:
  - Line 33: the incoming flow is appended to the window queues in arrival order.
  - Line 36: `UpdateDetection(flow, 1, 0)` creates or updates `IPRegistry[src_ip]` (lines 167-172).
  - Lines 41-56: the eviction loop pops expired flows from the queue head. For the 60 s window
    (`i == 2`) it calls `CheckToClearRecord(ip)`.
  - Lines 259-266, `CheckToClearRecord`: deletes `IPRegistry[ip]` when the 60 s counters
    `AccesedPortsAmount`, `OpenConnection`, `ClosedConnection` and `PSHAmount` are all ≤ 0. For
    a host whose flows in the window are ACK-only (`tcp_flags == 16`), all four counters stay 0.
  - **Line 61:** `flowIpProfile = self.flowData.IPRegistry[flow.src_ip]` raises `KeyError`
    because the entry for the current flow's IP has just been deleted.
- `modules/analysis/Scripts/main.py:35-56`: `ClassifyFlow` is called without exception
  handling. Only `KeyboardInterrupt` is caught. Any other exception leaves the `while True`
  loop, closes the consumer and ends the process.
- `compose.yaml`, service `analysis`: there is no `restart:` key (every other long-running
  service has `restart: unless-stopped`). A crash would therefore leave detection stopped,
  while importers and backend consumers keep running.

## Why the input is not time-ordered, even with one importer

- The importer emits a flow when it **expires**, not in `start_time` order.
- Flows are keyed by `src_ip` across the 6 partitions of `flows.normalized`.
- One analysis consumer receives the partitions interleaved in fetch batches.

The analysis input is therefore never strictly time-sorted. Concurrent importers add more
disorder.

## Reproduction

Use the evidence directory written by `scripts/nfr03-parallel-importers.sh` (see
[ANALYSIS-001](ANALYSIS-001-interleaved-dataset-state-interference.md#reproduction), step 1),
then run:

```bash
docker run --rm -v "$PWD/scripts:/s:ro" -v /tmp/nfr03-ev:/ev:ro netguard-analysis \
  python /s/nfr03-analysis-keyerror.py /ev/kafka_flows.tsv
```

The script replays each dataset alone through a fresh, unmodified `FlowProcessor`, in two
orders: consumption-like order and strictly sorted by `start_time`.

## Evidence (final run, 2026-12-02)

Full output: [docs/evidence/nfr03-2026-12-02/analysis_keyerror.txt](../evidence/nfr03-2026-12-02/analysis_keyerror.txt)

```text
nfr03-a consumption order: 24011 flows, KeyErrors=0
nfr03-a sorted by start_time: 24011 flows, KeyErrors=0
--- first KeyError (nfr03-b consumption order, flow #10559): {"start_time": "2013-02-26T22:06:22.147969Z",
    "duration_ms": 0.0, "src_ip": "172.16.133.14", "src_port": 62973, "dst_ip": "157.56.238.6",
    "dst_port": 443, "protocol": "TCP", "packets": 1, "bytes": 40, "tcp_flags": 16}
  File "/app/FlowHandler.py", line 61, in ClassifyFlow
    flowIpProfile = self.flowData.IPRegistry[flow.src_ip]
KeyError: '172.16.133.14'
nfr03-b consumption order: 23069 flows, KeyErrors=1
   flow #10559 ... itself_out_of_order=False (latest start seen before: 2013-02-26T22:06:21.944739Z)
nfr03-b sorted by start_time: 23069 flows, KeyErrors=0
all datasets sorted by start_time: 47080 flows, KeyErrors=0
```

The same flow failed in the first run's data as well
(`2013-02-26T22:06:22.147969Z`, `172.16.133.14`).

The live service did **not** hit this error in either NFR03 run: the interleaved order it
actually received did not trigger it. Analysis lag returned to 0, and the container kept the
same StartedAt with 0 restarts. So the issue is latent, but it is reproducible from real data
and a single dataset.

Observability note: `main.py` reports Kafka and processing errors with `print()` to stdout,
and the image does not set `PYTHONUNBUFFERED`. As a result `docker compose logs analysis` was
empty during the runs. Tracebacks go to stderr and would still be visible.

## Resolution (2026-12-02)

> **Historical: this solution is no longer in the code.** It was part of `main` from PR #14 until the rollback of 2026-12-04
> and can be read in commit `312de73`. It shows one possible approach, not the required one. All results below are for that version.

### Confirmed root cause

The registry profile's lifetime was decided only from four 60 s counters (`AccesedPortsAmount`,
`OpenConnection`, `ClosedConnection`, `PSHAmount`). ACK-only TCP flows change none of them, so
`CheckToClearRecord` deleted profiles that flows in the window queues still used, including
the profile of the flow being processed. The input order only decides whether another flow of
the same host keeps a counter non-zero at that moment. The defect itself is not an ordering
defect: the three recorded flows of `172.16.133.14` up to the failing one (already sorted by
`start_time`) raise the `KeyError` on their own, and so do two ACK-only flows 61 s apart.

### Correction

A reference count per profile (`FlowDetectionData.ActiveFlowRefs`):

- `ClassifyFlow` adds one reference per window queue the incoming flow is appended to (3).
- Every eviction from any window queue releases one reference of the evicted flow's profile.
- `CheckToClearRecord` keeps a profile while `ActiveFlowRefs > 0`. Otherwise it applies the
  existing counter checks. It is now called on eviction from any window, not only the 60 s
  one, so a profile is released as soon as its last flow leaves the windows (with unordered
  input that is not always the 60 s queue).
- The profile key follows the existing service-IP rule (`ProfileIp`: `src_ip`, or `dst_ip` when
  `src_ip == Config.serviceIp`).

Detection calculations, thresholds, windows and classification are unchanged. No exception
is suppressed.

Files: `modules/analysis/Scripts/FlowDetectionParams.py` (`ActiveFlowRefs`) and
`modules/analysis/Scripts/FlowHandler.py` (`ClassifyFlow`, new `ProfileIp`,
`CheckToClearRecord`).

### Verification

| Check | Original code | Fixed code |
|---|---|---|
| `nfr03-analysis-keyerror.py`, NFR03 run data (21:40) | B consumption order: 1 KeyError | 0 in all 5 runs |
| `nfr03-analysis-keyerror.py`, re-run data (22:08) | B consumption order: 1 KeyError (same flow #10559) | 0 in all 5 runs |
| full data, all orders, invariants (no exception, refs = queue entries, no negative counter, no stale profile) | n/a | OK for 117,240 replayed flows |
| detections, each dataset alone, consumption and sorted order | — | identical alert sequences to the original code; only the exception disappears |
| `Tests/ProfileLifecycleTests.py` (7 tests, including the recorded input in sorted, consumption and late order) | scenarios raise KeyError | pass |

Evidence: [docs/evidence/analysis-fix-2026-12-02/](../evidence/analysis-fix-2026-12-02/).

### Not changed (remaining)

Only the profile lifecycle is corrected. Detection results still depend on the order of flows
within a dataset (ANALYSIS-003).

`main.py` still has no handler for unexpected exceptions, and the `analysis` service still has
no `restart:` policy. The cause of this KeyError is removed, but any other unexpected exception
would still stop the service.
