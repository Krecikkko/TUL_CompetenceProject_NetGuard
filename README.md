# NetGuard

Network traffic anomaly detection for a controlled laboratory. Prepared captures are imported, normalized into flows,
analysed, stored and shown on a dashboard:

```text
PCAP / flow file -> pcap-importer -> Kafka -> analysis -> Kafka -> backend -> PostgreSQL -> REST API -> dashboard
```

The traffic simulator (F14) is not implemented. What has been tested, and what does not work yet, is in the
[test report](docs/testing/TEST_REPORT.md).

## Directory layout

```text
netguard/
├── compose.yaml                       # the full platform
├── .env.example
├── infrastructure/
│   └── kafka/
│       ├── compose.yaml               # broker and one-off topic initializer
│       ├── init-topics.sh             # desired topic inventory
│       └── smoke-test.sh              # broker and produce/consume test
├── compose.override.yaml              # dev-only: backend hot reload (auto-loaded)
├── backend/                           # Django REST API and persistence consumers
├── frontend/                          # React dashboard (nginx in Docker)
├── modules/
│   ├── pcap-importer/                 # importer: PCAP and flow files -> Kafka
│   └── analysis/                      # windows and detectors
├── scripts/                           # end-to-end, module and system tests
├── tests/
└── docs/
```

## Prerequisites

- Docker Engine + Docker Compose v2 with support for the top-level `include` directive (Compose 2.20+).
- Sufficient free disk and RAM for a local Kafka JVM.
- Bash for the included smoke test (Git Bash / WSL recommended on Windows).

## Start / stop

Run all commands from the monorepo root.

### 1. Configure environment variables

Create a local environment file from the provided template:

```bash
cp .env.example .env
```

Update `.env` with the required PostgreSQL and Django credentials.

You can generate a Django secret key using Python:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(50))"
```

> **Note:** The `.env` file contains sensitive configuration and must not be committed to Git. Ensure it is included in `.gitignore`.

### 2. Start the platform

Build and start all services (Kafka, PostgreSQL, Django backend, and frontend):

```bash
docker compose up --build -d
```

Docker Compose will:
- Start the Kafka broker and execute the one-shot topic initializer (`kafka-init`).
- Start PostgreSQL and wait until it becomes healthy.
- Automatically apply Django database migrations.
- Start the Django backend after its dependencies (PostgreSQL, migrations, Kafka topics) are ready.
- Start the frontend once the backend is healthy.

| Service | URL from your host | Address from other containers |
|---|---|---|
| Frontend (dashboard) | http://localhost:3000 | `frontend:80` |
| Backend (Django API) | http://localhost:8000/api/ | `backend:8000` |
| Kafka | `localhost:9094` | `kafka:9092` |
| PostgreSQL | not published | `postgres:5432` |

The frontend's nginx proxies `/api/` to `backend:8000`, so the browser only talks to port 3000.

The Django backend runs in development mode with **automatic code reloading**. Changes to Python source files are reflected without manually restarting the container.

> **Note:** Changes to `requirements.txt` or `Dockerfile` still require rebuilding the backend image:
>
> ```bash
> docker compose up --build -d backend
> ```

### 3. Verify running services

Check the status of all containers, including completed one-shot initialization jobs:

```bash
docker compose ps -a
```

Inspect Kafka topic initialization:

```bash
docker compose logs kafka-init
```

Inspect Django backend logs:

```bash
docker compose logs backend
```

Inspect PostgreSQL logs:

```bash
docker compose logs postgres
```

### 4. Verify Kafka

List available Kafka topics:

```bash
docker compose exec kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 --list
```

Run the Kafka integration smoke test (Linux, macOS, WSL, Git Bash):

```bash
bash infrastructure/kafka/smoke-test.sh
```

### 5. Verify Django

Once the backend is running, access the Django API at:

```text
http://localhost:8000/
```

Verify health-check endpoint at:

```text
http://localhost:8000/api/health/
```

Django database migrations are executed automatically during startup, so no manual migration command is required.

### 6. Create an account for the frontend and admin panel

To access the Django administration panel, create a superuser:

```bash
docker compose exec backend python manage.py createsuperuser
```

Follow the prompts to configure the administrator account. Use this account to
sign in to the frontend at `http://localhost:3000/` and to access the Django
administration panel:

The Django administration panel is available at:

```text
http://localhost:8000/admin/
```

**Important:** Store the superuser credentials securely. For local development, you may save them in a file named `django-suser.txt` in the project root. Do not commit administrator credentials to the repository.

The read-only data API requires an authenticated session. Login is CSRF-protected
and limited to five attempts per minute per client IP; authenticated API traffic
is also rate-limited. Health checks remain public. Django's admin interface is
restricted to active staff users by Django's built-in permissions.

Superuser creation is only required once, provided the PostgreSQL database volume is preserved.

### 7. Stop the platform

Stop and remove running containers while preserving PostgreSQL data and Kafka history:

```bash
docker compose down
```

Restart the platform later using:

```bash
docker compose up -d
```

To rebuild images after changing dependencies or Docker configuration:

```bash
docker compose up --build -d
```

> **Warning:** Avoid running `docker compose down -v` unless you explicitly intend to delete persistent data. The `-v` flag removes Compose-managed volumes, including PostgreSQL database storage and Kafka history.


## Topics — aligned to the communication diagram

| Topic | Producer | Consumers / groups | Partitions | Retention |
|---|---|---|---:|---|
| `flows.normalized` | Flow extraction / normalization / features | Analysis workers (`netguard-analysis`), independent flow persistence (`netguard-flow-consumer`) | 6 | 24 h |
| `detections.created` | Analysis workers publishing detection candidates | Backend classification/persistence (`netguard-detection-consumer`) | 3 | 7 d |

Topic names are established by the provided **Message broker communication diagram**. Partition counts, consumer-group IDs, and retention are **proposed technical defaults**, not mandatory project requirements. The backend classifies and persists detections after consuming detection events, as shown in that diagram. If the implementation team chooses to publish fully classified records instead, update the contract and diagram together.

**IMPORTANT:** The network-flow model is detailed in *Test Data and Demonstration Environment*, section 3. The Kafka payload formats are defined in `contracts/kafka/` (fields mirror the backend models; v1 messages carry no identifiers or version field). Preserve event timestamps across Kafka and storage. Never expose simulation ground-truth labels as detector features.

## Connection settings

| Client location | Bootstrap servers |
|---|---|
| Container joined to `netguard` network | `kafka:9092` |
| Process running on your host | `localhost:9094` (or configured `KAFKA_HOST_PORT`) |

All Kafka listeners use PLAINTEXT. The external listener is bound to **127.0.0.1** for a local demo only. Do not expose the broker to an untrusted network. For production use, add authentication, authorization, TLS, and multiple brokers/replicas.

### Scale the consumers

`flows.normalized` has six partitions, so up to six instances can store flows. Set the number in `.env`:

```text
FLOW_CONSUMER_REPLICAS=6
```

**Run only one analysis instance.** Flows are partitioned by source address. With several instances, each one sees only a part of
the traffic, so totals, statistics and alerts are wrong. A restart or a crash of the analysis also clears its time windows.

Measured results are in [PERFORMANCE_REPORT.md](docs/testing/PERFORMANCE_REPORT.md).

## Semantics and limitations

- Kafka single-node KRaft broker: suitable for development / lab demonstrations, **not broker high availability**.
- Six input partitions permit two or more active analysis consumers; see [PERFORMANCE_REPORT.md](docs/testing/PERFORMANCE_REPORT.md) for measured capacity and latency.
- Default broker auto-topic creation is disabled. `kafka-init` creates known topics idempotently; changing partition count later is a separate migration (topic creation won't resize existing topics).
- Use consumer manual offset commits after successful processing and durable writes, producer acknowledgements/idempotence, unique event/detection IDs, and DB upsert/deduplication for at-least-once processing. Do not claim exactly-once end-to-end persistence without additional design.
- Event-time windows **1 s, 10 s, 60 s**, late-event rules, restart recovery, and consistent aggregate ownership must be implemented and tested in analysis services; Kafka alone does not provide them. Partitioning by source IP might work for per-source detectors, but per-destination detectors need an explicit repartitioning or shared-state strategy.
- Test plan thresholds are **5,000 normalized flows/s for 300 seconds** and **p95 acceptance-to-detection creation ≤ 3 s** at the same rate. The measured results are in [PERFORMANCE_REPORT.md](docs/testing/PERFORMANCE_REPORT.md).
- Controlled synthetic traffic and prepared PCAP/flow datasets only. No production traffic or actual network attacks.

## Analysis configuration

The analysis reads its configuration once, at start (`modules/analysis/Scripts/Config.py`, environment variables in
`compose.yaml`). **A change takes effect only after the analysis container is recreated**
(`docker compose up -d analysis`). At start, the analysis publishes the parameters in effect to the Kafka topic
`analysis.config`. The backend stores every version (`AnalysisConfiguration`), and `GET /api/config/` returns the
current one and the history.

| Variable | Default | Meaning |
|---|---|---|
| `NETGUARD_SERVICE_IP` | `184.0.48.150` | address of the monitored service (Brute Force and DoS rules, attribution of detections) |
| `NETGUARD_ANALYSIS_BATCH` | `2000` | flows per Kafka poll and offset commit |
| `NETGUARD_DATASET_IDLE_SECONDS` | `900` | an idle dataset's in-memory state is dropped after this time |
| `NETGUARD_PER_HOST_STATISTICAL` | `0` | `1` enables the per-host statistical checks in addition to the per-window ones |
| `ANALYSIS_REPLICAS` | `1` | number of analysis instances. Flows are keyed by dataset id and the state is per dataset, so each import is processed by one instance. The NFR02 benchmark used 2. |

Thresholds (`PortConnectedTresh`, `BruteConnectionsTresh`, `AbnormalBaselineRatio`, `AbnormalMinFlows`, …) are
constants in `Config.py`. Windows are tumbling event-time windows of 1, 10 and 60 s, and the analysis state is kept
separately per dataset id (`netguard-dataset-id` header).

## Runbook checks

```bash
# Live state
docker compose ps -a
# Broker diagnostics
docker compose logs --tail=100 kafka
# Topic status
docker compose exec kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 --describe --topic flows.normalized
# Consumer group lag (after applications create groups)
docker compose exec kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server kafka:9092 --all-groups --describe
```

See the project's specification (F04, F05, F15; NFR01–05 and NFR08), test plan (TC-005, TC-020–025), and message-broker communication diagram.

## End-to-end workflow

To run the full single-importer pipeline (PCAP → Kafka → analysis → PostgreSQL → API → frontend) and its smoke test, see [docs/E2E_INTEGRATION.md](docs/E2E_INTEGRATION.md).

## Developer Documentation

- [Kafka Integration Guide](docs/NetGuard_Kafka_Integration_Guide_EN.md)
- [Tests and CI](docs/testing/CI_CD.md)
- [Demonstration](docs/testing/DEMO.md)
- [Kafka Message Contracts](contracts/kafka/README.md)
- [Kafka Producer & Consumer Examples](examples/kafka/README.md)
