# Evidence of the system test after the rollback

Application: `main` at `7a27ce5`. Summary: [summary.json](summary.json). Explanation: [test report](../../testing/TEST_REPORT.md).

| Files | Content |
|---|---|
| `functional.json`, `quality.json`, `resilience.json`, `security.json` | Every check with its result, commit, time and duration |
| `quality-results.json` | Detection quality for each method and anomaly type |
| `performance-run1.json` | The formal load run, with a sample every 5 s |
| `performance-on-battery.json`, `performance-invalid-host-pause.json`, `performance-preliminary.json` | Same test on battery; a run that was interrupted by standby; short check before the formal runs |
| `importer-capacity.json` | Import of 1.5 million flows |
| `tc024-*.json` | Crash tests |
| `parallel-importers.txt` | Two importers at the same time (TC-023) |
| `defect-reproductions.txt` | Issues #9, #10, #11 and #12 |
| `clean-deployment.txt` | Deployment and demonstration from a fresh clone |
| `module-suites.txt` | Results of the module test suites |
| `images.txt` | IDs of the tested images |

The test data is the same as before the rollback: [manifest.json](../final-2026-12-03/manifest.json). Captures, generated workloads and complete
Kafka contents are not stored.
