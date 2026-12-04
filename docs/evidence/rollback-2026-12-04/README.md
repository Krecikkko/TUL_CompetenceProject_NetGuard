# Verification of the rollback (2026-12-04)

Checks that the fixes of PR #14 and #15 are removed and the basic workflow still works. This is not a system test, and nothing
here says that a requirement is met. The stack was a new, isolated Compose project; the normal stack was not used.

| Check | Result |
|---|---|
| All images build, Compose files are valid | Yes |
| Importer tests / contract tests | 185 / 11 passed |
| Older analysis tests (`AlertTests`, `BasicTests`, `DetectionTests`, `StressTests`) | The same tests fail as on `main` before the rollback (#30) |
| `scripts/e2e-smoke-test.sh`, one importer | Passed: 2,002 flows and 15 detections, the same in Kafka, database, API and frontend ([log](e2e-smoke-test.txt)) |
| Kafka key | `src_ip` for all 2,002 messages; the dataset header is still there |
| Defects #9, #10, #11 and #12 | All reproduced ([output](defect-reproductions.txt)) |

Not tested: several importers at the same time, several analysis instances, NFR01 and NFR02.
