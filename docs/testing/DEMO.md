# Demonstration

PCAP captures go from a file through the real importer, Kafka, the analysis and the backend to the dashboard.

**Prerequisites:**
- Docker with Compose v2.
- Python 3.12+ with the `.venv` (run `scripts/test-modules.sh importer` once).
- `.env` (`cp .env.example .env`).
- The captures of [TEST_DATA_MANIFEST.md](TEST_DATA_MANIFEST.md).

The scenarios and checks are the same as in the automated tests ([scenarios.json](../../scripts/system-test/scenarios.json),
[scenario.py](../../scripts/system-test/scenario.py)). No detection is injected and nothing is simulated: a scenario
that fails is shown as failed. The synthetic fixtures are generated offline into PCAP files and are never transmitted on
a network.

## Before the presentation

```bash
cd <repository>
scripts/run_demo.py --check          # demo stack running? all captures present with the catalogued size?
scripts/run_demo.py                  # if the stack is not running: answer "y" (builds and starts it, a few minutes)
```

To start from an empty demo database, use menu item `r`, or run:

```bash
COMPOSE_PROJECT_NAME=netguard-systest-demo FRONTEND_HOST_PORT=23100 BACKEND_HOST_PORT=28100 \
  KAFKA_HOST_PORT_OVERRIDE=29194 scripts/system-test/stack.sh fresh
```

## Menu

```
NETGUARD – LIVE DEMONSTRATION  [demo stack]
  1. Normal Traffic (benign control)  [synthetic]
  2. Port Scan (SynScan)
  3. DoS-like (Slowloris)
  4. Brute Force-like (laboratory fixture)  [synthetic]
  5. Abnormal Connection Pattern (rule-based)  [synthetic]
  6. Statistical Anomaly Detection (z-score)  [synthetic]
  7. Multiple Importers (Slowloris split in 2)
  8. Resilience: analysis killed during a Slowloris import
  a. Run all scenarios
  r. Reset dedicated demo data
  0. Exit
```

Direct execution: `scripts/run_demo.py 3` or `scripts/run_demo.py slowloris`. The names are listed by
`scripts/system-test/scenario.py --list`. Scenarios without a menu number can also be run directly: `normal-real`
(smallFlows), `smoke`, `brute-https` and `resilience-consumer`.

**Dashboard:** <http://127.0.0.1:23100>. The runner prints the login: user `demo` with a random password, or the
password in `NETGUARD_DEMO_PASSWORD` if that is set. No password is stored in the repository.
For the presentation, set your own password in the shell (`export NETGUARD_DEMO_PASSWORD=...`, not in a file). The
runner then keeps the account unchanged, so an open dashboard stays logged in when the runner is restarted. With a
random password, each start sets a new one and logs out open dashboards.

## What each scenario does

For each scenario the runner does the following:
1. Prints the capture, the expected anomaly and the serviceIp.
2. Restarts the analysis with that serviceIp and verifies it through `GET /api/config/`.
3. Imports the capture with the real importer under a new dataset id.
4. Shows the progress: published flows, the analysis backlog and detections.
5. Waits until everything is stored.
6. Prints the detections of this import, the verdict, any failed check and a direct link to one detection
   (`/detections/<id>`).

| # | Expected | Hosts |
|---|---|---|
| 1 | no RULE detection (statistical observations possible) | 198.18.0.0/16 synthetic, service 198.18.0.10 |
| 2 | PORT_SCAN, RULE | 172.16.0.8 → 64.13.134.52 |
| 3 | DOS_LIKE, RULE | 192.168.1.101 → 192.168.1.100 |
| 4 | BRUTE_FORCE_LIKE, RULE in 12:01:00–12:01:30 | 198.19.66.6 → 198.18.0.10:22 (synthetic) |
| 5 | ABNORMAL_CONNECTION_PATTERN, RULE in the surge | synthetic, service 198.18.0.10 |
| 6 | ABNORMAL_CONNECTION_PATTERN, STATISTICAL in the surge | same capture as 5 |
| 7 | DOS_LIKE, RULE with two importers in parallel. Known artifact: when the importers drift apart in event time, 2 to 5 of its DOS_LIKE detections lie in a window with no flow of the attacker pair (late flows counted on arrival, see KNOWN_LIMITATIONS); the runner's check failed in 1 of 4 rehearsal runs. Open a detection of scenario 3 to show window evidence. The DOS_LIKE detections still appear; if the check fails live, explain it as this limitation or run item 7 again | as 3 |
| 8 | DOS_LIKE, RULE after the analysis has been killed (SIGKILL) and restarted by Docker | as 3 |

## On the dashboard

1. **Detections:** newest first. Filter by type, method, severity, source and dataset.
2. **Detection detail:**
   - type, method, severity, confidence;
   - the explanation with the measured value and the threshold;
   - the features (Ports Scanned, Unique destination ports/addresses, Connections in window, New connections per second,
     Packets/Bytes per second; Z-score for statistical detections);
   - the time window.
3. **Evidence / Input Provenance:**
   - the dataset id, the ingestion (import) id and the flow that triggered the detection;
   - the window's flows (`GET /api/detections/<id>/flows/`).
4. **Window statistics:** flows, bytes, packets, connections, unique destination ports and addresses, and the new
   connection rate.
5. **Configuration in effect:** `GET /api/config/`, which holds the serviceIp and the thresholds published by the
   analysis at start.

## Stop and restart during the demonstration

- Stop the demo stack and keep its data: `COMPOSE_PROJECT_NAME=netguard-systest-demo docker compose stop`. Restart
  just the analysis: `COMPOSE_PROJECT_NAME=netguard-systest-demo docker compose restart analysis`.
- Start it again with `scripts/run_demo.py` (answer `y`).
- Remove the demo stack and its data: `COMPOSE_PROJECT_NAME=netguard-systest-demo FRONTEND_HOST_PORT=23100 BACKEND_HOST_PORT=28100 KAFKA_HOST_PORT_OVERRIDE=29194 scripts/system-test/stack.sh down`.

## Normal stack instead of the demo stack

```bash
NETGUARD_TEST_USER=<user> NETGUARD_TEST_PASSWORD=<password> scripts/run_demo.py --main-stack
```

This shows the results on `docker compose up` (dashboard <http://127.0.0.1:3000>). Its analysis is restarted with each
scenario's serviceIp, and restored to the default when the runner ends. No data is deleted, and `r` is not available.

## What to expect

- The analysis keeps its state per dataset id. It is still restarted before every scenario, so that the serviceIp
  matches the capture. A change of serviceIp or of thresholds always needs a restart of the analysis.
- Besides the expected anomaly, the real captures raise further detections, which are listed as observations. For
  example, Slowloris also raises rule-based Abnormal Connection Pattern alerts during its connection surge, and the
  synthetic captures raise a few statistical alerts on baseline hosts.
- The Brute HTTPS capture (`scripts/run_demo.py brute-https`) is supplementary. Its timestamps are not those of a
  brute-force run, so it stays below the thresholds and is not used as evidence for Brute Force (see
  [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md)).
- After the performance benchmark (millions of flows), use a fresh demo stack. The API is paginated, but the overview
  queries become slower.
