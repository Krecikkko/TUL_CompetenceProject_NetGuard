# ANALYSIS-003 evidence (2026-12-03)

> **Historical.** The tested solution (commit `e0e30ee`) was reverted on 2026-12-04. The results do not describe the current code.

Branch `fix/flow-event-ordering`, base 312de73. Files named `real-stack-*` come from the real Compose
stack (isolated projects, real broker, six partitions); the others were produced without Docker. See [the issue document](../../issues/ANALYSIS-003-flow-ordering.md).

| File | Content |
|---|---|
| `window-and-content-verification.txt` | `scripts/analysis-003-verify.py`: window contents, de-duplication, and detection contents of equivalent inputs |
| `mock-broker-runs.txt` | Two importers at the same time against a mock broker, three runs: consumption order, contents, latency |
| `unit-tests.txt` | Importer and analysis unit tests, with a comparison against the failures from before this change |
| `performance.txt` | Importer timing and memory before and after; analysis engine throughput |
| `real-stack-live-order.txt` | Order in which the live analysis service processed the flows, detection equivalence, latency and memory; ends with a negative control using the old importer |
| `real-stack-order-excerpt.txt` | A few consecutive flows of that order |
| `real-stack-consoles.txt` | Output of the smoke test and of the NFR03 test (three runs) |
| `real-stack-reproductions.txt` | ANALYSIS-001, -002 and -003 tools on the two parallel runs |
| `real-stack-state.txt` | Database, API and frontend counts, container states and restart counts per run |
| `real-stack-runner.sh.txt` | The script that ran the scenarios, with local paths replaced |
| `analysis-003-*.py.txt`, `compose.analysis-003-recorder.yaml.txt` | Recorder and order check of the live runs. They need commit `119b7b1`, where they are in `scripts/` |
