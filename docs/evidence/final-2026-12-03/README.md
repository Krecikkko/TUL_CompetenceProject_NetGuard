# Evidence of the final system test

Summary: [summary.json](summary.json). Explanation: [test report](../../testing/TEST_REPORT.md).

| Files | Content |
|---|---|
| `functional.json`, `quality.json`, `resilience.json`, `security.json` | Every check with its result, commit, time and duration |
| `performance-run1.json` to `-run3.json` | The three formal load runs, with a sample every 5 s |
| `importer-capacity.json`, `…-earlier-run.json` | Import of 1.5 million flows |
| `tc024-*.json` | Crash tests. `before-restart-policy/` is the same test without the infrastructure change, `two-analysis-instances/` with two instances. |
| `parallel-importers.txt` | Two importers at the same time (TC-023) |
| `clean-deployment.txt` | Deployment and demonstration from a fresh clone |
| `module-suites.txt` | Results of the module test suites |
| `manifest.json` | Test data with checksums, labels and seeds |

Captures, generated workloads and complete Kafka contents are not stored.
