# Tests and CI

## Run the tests locally

Needs Docker with Compose v2, Python 3.12+ (with `venv`), Node 22+ and a `.env` file (`cp .env.example .env`). PCAP
scenarios also need the captures of [TEST_DATA_MANIFEST.md](TEST_DATA_MANIFEST.md) at their paths.

### Module suites

| What | Command | Duration |
|---|---|---|
| All module suites | `scripts/test-modules.sh` | 5 min |
| One suite | `scripts/test-modules.sh importer` (`analysis`, `contracts`, `kafka`, `backend`, `frontend`) | 1 min |
| One analysis test module | `scripts/test-modules.sh analysis:DetectionTests` | seconds |
| Regression check for #9 (per-dataset analysis state; passes since Stage 3) | `scripts/test-modules.sh known-defects` | seconds |

### System tests (isolated stack `netguard-systest`)

Prepare once per shell: `source scripts/system-test/env.sh`, then `scripts/system-test/stack.sh up` (builds and starts the
isolated stack; `fresh` empties it, `down` removes it). After a change to the analysis code, rebuild its image
(`docker compose build analysis`; after a backend change also `backend`, the two consumers share that image): the scenario runner refuses to run if the analysis does not use the requested serviceIp.

| What | Command | Duration |
|---|---|---|
| List the PCAP scenarios | `.venv/bin/python scripts/system-test/scenario.py --list` | – |
| All PCAP scenarios (functional) | `.venv/bin/python scripts/system-test/scenario.py all` | 5 min |
| One anomaly scenario | `.venv/bin/python scripts/system-test/scenario.py synscan` (`slowloris`, `brute-force`, `abnormal`, `statistical`, `normal`, `normal-real`, `smoke`, `brute-https`) | 1 min |
| Analysis replay rule (re-import of a dataset, concurrent imports) | `scripts/test-modules.sh analysis:ReplayTests` | seconds |
| Multiple importers (NFR03) | `.venv/bin/python scripts/system-test/scenario.py multi-importer` | 1 min |
| Representative resilience (NFR04) | `.venv/bin/python scripts/system-test/scenario.py resilience` (analysis killed), `resilience-consumer` (flow consumer killed) | 1 min each |
| Regenerate the synthetic captures (offline, deterministic) | `.venv/bin/python scripts/system-test/make_abnormal_pcap.py --kind abnormal\|normal\|brute` | seconds |
| Security, incl. invalid Kafka messages (NFR06, F04) | `scripts/system-test/run-campaign.sh test-results/campaign security` | 5 min |
| Detection quality (F06, F07) | `scripts/system-test/run-campaign.sh test-results/campaign quality` | 15 min |
| Performance diagnostic (NFR01, NFR02) | `scripts/system-test/run-campaign.sh test-results/campaign perf-diagnostic` | 3 min |
| Formal performance run (NFR01, NFR02) | `scripts/system-test/run-campaign.sh test-results/campaign performance` | 15 min |
| Formal performance run with two analysis instances (the configuration that meets NFR02) | `ANALYSIS_REPLICAS=2 scripts/system-test/run-campaign.sh test-results/campaign performance` | 15 min |
| Importer-only publication capacity (1.5 M-flow file) | `scripts/system-test/run-campaign.sh test-results/campaign capacity` | 10 min |
| Flow-fixture functional cases TC-001 … TC-036 | `scripts/system-test/run-campaign.sh test-results/campaign functional` | 45 min |
| Extended resilience under synthetic load | `scripts/system-test/run-campaign.sh test-results/campaign resilience-extended` | 20 min |
| Default campaign (everything except the formal performance run) | `scripts/system-test/run-campaign.sh` | 1.5 h |
| Smoke test PCAP → dashboard on the normal stack | `scripts/e2e-smoke-test.sh` | 3 min |

`scenario.py` writes `test-results/scenarios/scenarios.json` (summary) and `scenario-<name>.json` (detections, checks,
observations). `run-campaign.sh` starts every stage on an empty isolated stack; inside the `scenarios` stage only the
analysis is restarted between scenarios. Every command exits with 1 if a test did not pass.

**Statuses.** PASS: every check held. FAIL: a check did not hold; scenarios with a documented cause carry
`known_failure`; since Stage 3 no scenario has one. `brute-https` is supplementary (no expected detection, see
[KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md)). BLOCKED: the run could not be completed (missing capture, stack not ready, wrong serviceIp,
timeout) and says nothing about the system.

**Acceptance of a PCAP scenario.** At least one detection of the expected type and method that involves the scenario's
hosts (for the synthetic capture: that falls into the anomaly interval), with valid mandatory fields (type, source,
destination, severity, confidence in [0, 1], timestamps, explanation, feature values) and retrievable through the API
with its time window; all flows and detections of the import stored. Counts, exact confidence values and explanation
texts are not compared. Other detections are listed as observations.

The isolated projects use their own network, volumes and ports (test stack: API 28000, dashboard 23000, Kafka 29094;
demo stack: 28100, 23100, 29194). The normal stack and its data are not touched.

## Run in GitHub Actions

| Workflow | Starts | Contains |
|---|---|---|
| `CI` (`.github/workflows/ci.yml`) | Pull request, push to `main`, manually | Compose and script checks, module suites, Kafka and PostgreSQL integration, all images, end-to-end smoke test |
| `System test campaign` (`.github/workflows/system-test.yml`) | Manually, or with the label `system-test` on a pull request | Stages that need no capture: `functional quality security resilience-extended scenario:statistical scenario:abnormal` |

Each module suite is a separate job. Failing suites stay red: nothing is skipped, retried or ignored. The job
`Known defect (#9)` is kept as a regression check for #9 (green since Stage 3). The captures are not in Git, so the PCAP
scenarios that need them run locally only. Performance is measured on a reference machine only, because shared GitHub
runners are slower and vary.

There is no automatic deployment: the project has no deployment target. `main` is not protected, so a red check does not
block a merge. To change that, a repository administrator can require the `CI` jobs in the branch settings.
