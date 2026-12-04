# Re-verification after the ANALYSIS-001 / ANALYSIS-002 fixes (2026-12-02, isolated project `netguard-nfr03`)

> **Historical.** The tested fixes (commit `312de73`) were reverted on 2026-12-04. The results do not describe the current code.

Branch `fix/analysis-state-and-ordering` (based on `feature/parallel-importers` @ 25ae575), analysis
image rebuilt from the fixed code. The evidence from before the fixes is unchanged in
[`../nfr03-2026-12-02/`](../nfr03-2026-12-02/). Host paths are replaced by `.` / `<scratch>`.

| File | Content |
|---|---|
| `unit-tests-baseline.txt`, `unit-tests-final.txt` | `python -m unittest discover -s Tests -p '*Tests.py'` in the analysis image, before and after (19 → 39 tests; the same 39 failures + 1 error in both, see below) |
| `analysis_keyerror-original-code.txt` | ANALYSIS-002 script, **original** code, on this run's published flows (KeyError reproduced) |
| `analysis_keyerror.txt` | ANALYSIS-002 script, fixed image (0 KeyErrors) |
| `profile-lifecycle-invariants.txt` | full-data check of the fixed code: no exceptions, reference counts = queue entries, no negative counters, no stale profiles |
| `analysis_replay.txt` | ANALYSIS-001 replay through the production `DatasetRouter` (isolated / sequential / interleaved), the legacy single shared state, and the live result |
| `dataset-a-solo-vs-concurrent.txt` | dataset A imported alone live vs concurrently with B, each against the replay of its own published sequence |
| `within-dataset-order-sensitivity.txt` | one dataset, one state, three orders of the same flows (ANALYSIS-003, not changed). Input: the flows of the 21:40 run in `../nfr03-2026-12-02/` |
| `single-importer-order-sensitivity.txt` | the same comparison on the output of one importer run without Kafka (added 2026-12-03) |
| `e2e-smoke-test.txt` | `scripts/e2e-smoke-test.sh` (single importer), `RESULT: PASSED` |
| `parallel-*.txt/json/tsv` | `scripts/nfr03-parallel-importers.sh` (two concurrent importers), `RESULT: PASSED`, exit 0 |
| `main-stack-before.txt`, `main-stack-after.txt` | normal `netguard` stack, identical before and after |

## Reading the unit test counts

`unittest` counts test methods in "Ran N tests", but counts every failing **subtest** in
"failures". The 39 failures are 36 subtest failures (12 test methods × 3 windows) and 3 plain
test failures. With the 1 error, 16 test methods do not pass:

| | Test methods run | Passing | Not passing |
|---|---:|---:|---:|
| Before the fixes | 19 | 3 | 16 |
| After the fixes | 39 | 23 | the same 16 |

The 20 added tests all pass. The failing test and subtest names and the assertion messages are
identical before and after (compared again on 2026-12-03), so there is no new failure. 36 of the
failures are severity spellings the older tests expect (`'MEDIUM' != 'Medium'`,
`'CRITICAL' != 'Severe'`). These older failures were not changed.

Not committed (large, regenerable): `kafka_flows.tsv` (19 MB), `kafka_detections.jsonl`, API dumps,
the solo-run Kafka dump.
