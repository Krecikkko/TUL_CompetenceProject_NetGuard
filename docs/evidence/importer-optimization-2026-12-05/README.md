# Evidence: importer-optimization-2026-12-05

Independent verification of `origin/importer_optimization` (commit `597a411`)
executed on 2026-12-05.

## Files

| File | Contents |
|---|---|
| `capacity-run2.json` | Full 1.5M-flow capacity benchmark, run 2: complete raw output of `importer_capacity.py` (41,968 flows/s) |
| `importer-tests.xml` | JUnit XML: 190 importer tests PASS |
| `contracts-tests.xml` | JUnit XML: 11 contract tests PASS |
| `images.txt` | Docker image digests used in the test stack |

## Missing raw output for run 1

`importer_capacity.py` writes to one fixed file (`importer-capacity.json`), so
run 2 overwrote the output of run 1. The run 1 figures in the reports
(48,292 flows/s, 31.1 s, 346 MiB) were copied from the console of the
verification session, and no raw file backs them. The conclusion for #36 does
not rely on run 1: run 2 alone exceeds the 5,000 flows/s target by more than 8×.

The NFR03 parallel-importer result is quoted in
[IMPORTER_OPTIMIZATION_REPORT.md](../../testing/IMPORTER_OPTIMIZATION_REPORT.md)
from the console output of the test script and has no separate file here.

## Branch / commits

- Verification branch: `test/importer-optimization-verification`
- Developer commit: `597a411` (NFR_01 importer optimization)
- Main baseline: `f94886c`
