# Tests and CI

## Run the tests locally

Needs Docker with Compose v2, Python 3.12+ (with `venv`), Node 22+ and a `.env` file (`cp .env.example .env`).

| What | Command | Duration |
|---|---|---|
| All module suites | `scripts/test-modules.sh` | 5 min |
| One suite | `scripts/test-modules.sh importer` (`contracts`, `kafka`, `backend`, `frontend`, `analysis`, `analysis:AlertTests`) | 1 min |
| Smoke test PCAP → dashboard, on the normal stack | `scripts/e2e-smoke-test.sh` | 3 min |
| Reproduce the known defects #9 and #10 (fails as long as they exist) | `scripts/test-modules.sh known-defects` | 1 min |
| Complete system test campaign | `scripts/system-test/run-campaign.sh` | 2 h |
| One campaign stage | `scripts/system-test/run-campaign.sh test-results/campaign security` | 5–60 min |

Results are written to `test-results/`, which Git ignores. Every command exits with 1 if a test failed.

The campaign and the `kafka` and `backend` suites use their own Compose project `netguard-systest`, with its own network,
volumes and ports (API 28000, dashboard 23000, Kafka 29094). The normal stack and its data are not touched. Start, empty or
remove that stack with `scripts/system-test/stack.sh up`, `fresh` or `down`.

## Run in GitHub Actions

| Workflow | Starts | Contains |
|---|---|---|
| `CI` (`.github/workflows/ci.yml`) | Pull request, push to `main`, manually | Compose and script checks, module suites, Kafka and PostgreSQL integration, all images, end-to-end smoke test |
| `System test campaign` (`.github/workflows/system-test.yml`) | Manually, or with the label `system-test` on a pull request | `run-campaign.sh` without the performance stages |

Each module suite is a separate job. Failing suites stay red: nothing is skipped, retried or ignored. The jobs
`analysis:AlertTests`, `analysis:BasicTests` and `analysis:DetectionTests` fail at the moment, see
[KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md). The job `Known defects (#9, #10)` is no regular suite. It reproduces two open defects and turns
green when both are fixed. Logs and JUnit files are attached to each run as artifacts.

Performance is measured on a reference machine only, because shared GitHub runners are slower and vary.

There is no automatic deployment: the project has no deployment target. `main` is not protected, so a red check does not block
a merge. To change that, a repository administrator can require the `CI` jobs in the branch settings.
