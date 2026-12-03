# NetGuard Kafka tests: contracts and integration

These tests verify Kafka topic provisioning and actual JSON producer → Kafka → consumer round trips for both `flows.normalized` and `detections.created`. All test payloads come from controlled synthetic fixtures; no real-network traffic is used.

In GitHub Actions these tests run in the `Integration` and `Unit (contracts)` jobs of [ci.yml](../.github/workflows/ci.yml).
All tests and workflows are described in [testing/CI_CD.md](testing/CI_CD.md).

The integration test creates its own consumer group for each case, publishes one **unique** event per topic and reads it back.
It checks payload, key, partition and offset, and that `prepare_flow_for_detection` leaves no `scenario_label`.

This is a real Kafka integration test, but it does not show that all NetGuard services work together.

## Run locally (Linux / WSL)

From the repository root (preferably within an activated virtual environment):

```bash
bash scripts/test-kafka-ci.sh
```

It installs Python dependencies, runs validation/unit tests, starts/reuses the Kafka broker, initializes topics and executes integration tests. Local script **keeps Kafka and its data volume running**. Python, pip, Docker Engine and Docker Compose v2 are required.

To run only the broker-dependent tests against your already-running Kafka:

```bash
python3 -m pip install -r examples/kafka/requirements.txt pytest
KAFKA_BOOTSTRAP_SERVERS=localhost:9094 python3 -m pytest tests/test_kafka_integration.py -v -s
```

Run the tests only in a lab/development Kafka instance: they add test messages to the two shared topics. Do not point them at production-like application workloads without coordinating with the team. Use separate test namespaces/clusters if the team wants full isolation.

## Consumer groups and delivery expectations

The test uses per-run `netguard-ci-<uuid>` groups to avoid taking partitions from `netguard-analysis` or backend persistence groups. It uses `auto.offset.reset=latest` **only after** waiting for partition assignment, preventing a first-subscription race; each run publishes a payload made unique by a per-run token. Consumers turn off auto-commit and manually commit after verification.

The test cannot guarantee exactly-once business processing; application services still need idempotency and recovery rules. CI uses uniquely generated identifiers to allow repeated runs.

## Troubleshooting

- **Connection refused / timeouts:** `docker compose ps -a`; `docker compose logs kafka`; check host port `9094` and ensure no other service occupies it.
- **Unknown topic:** `docker compose logs kafka-init`; ensure init finished with exit code 0 and topic names match the contracts.
- **No partition assignment:** inspect group/network state, broker health, listener addresses; `localhost:9094` is for programs on your Linux/WSL host, not other Docker containers (those use `kafka:9092`).
- **Schema rejection:** `python3 contracts/kafka/validate.py`; make sure fixtures and schemas are from the same contract version.
- **Failure only on GitHub:** open the failed run and download its `results-…` artifact.

## Source alignment

F04 (message broker inter-component communication), F15 (trace identifiers), NFR05 (reproducible startup), NFR07 (automated tests) and the test plan's broker integration cases are the immediate targets. Later end-to-end and nonfunctional acceptance tests are separate work.
