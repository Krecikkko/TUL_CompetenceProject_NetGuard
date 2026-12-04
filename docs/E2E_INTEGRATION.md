# NetGuard — single-importer end-to-end workflow

How to run and check the integrated pipeline with one importer instance:

```
PCAP ─▶ pcap-importer ─▶ flows.normalized ─┬─▶ analysis ─▶ detections.created ─▶ backend-detection-consumer ─┐
                                           └─▶ backend-flow-consumer ──────────────────────────────────────┴─▶ PostgreSQL ─▶ REST API ─▶ frontend
```

All commands run from the repository root. They need Docker with Compose v2 and a `.env` file (`cp .env.example .env`).

## 1. Start the application

```bash
docker compose up -d --build
docker compose ps        # kafka/postgres/backend healthy; kafka-init and migrate "Exited (0)"
```

Services: `kafka`, `kafka-init` (creates the topics), `postgres`, `migrate` (applies Django migrations), `backend` (REST API), `backend-flow-consumer`, `backend-detection-consumer`, `analysis` and `frontend`. The importer is not started by `up`, because it sits behind the `importer` profile.

## 2. Run the importer (one instance)

```bash
# A capture placed in ./data/pcap-input (mounted read-only at /data/input):
cp modules/pcap-importer/tests/data/pcap/synscan.pcapng data/pcap-input/
docker compose --profile importer run --rm pcap-importer pcap /data/input/synscan.pcapng
```

The importer prints `kafka: topic=flows.normalized delivered=N/N`. `synscan.pcapng` yields 2002 flows, and the analysis module raises `PORT_SCAN` detections for it.

Importing the same capture again publishes and stores its flows a second time, because flows are not de-duplicated.

Known defects of the analysis module:

- It keeps one state for all imports until it restarts. Earlier imports (GitHub issue #12) and imports that run at the same time (#9) can change the detections. Run `docker compose restart analysis` before an import whose detections you want to compare.
- The detections also depend on the order in which the flows arrive (#11).
- Some valid flows stop the service (#10). If no detections appear, check `docker compose ps -a analysis` and start it again with `docker compose up -d analysis`.

## 3. Observe Kafka messages

```bash
K="docker compose exec -T kafka /opt/kafka/bin"
$K/kafka-get-offsets.sh --bootstrap-server kafka:9092 --topic flows.normalized
$K/kafka-get-offsets.sh --bootstrap-server kafka:9092 --topic detections.created
$K/kafka-console-consumer.sh --bootstrap-server kafka:9092 --topic detections.created \
  --from-beginning --max-messages 5 --timeout-ms 10000
$K/kafka-consumer-groups.sh --bootstrap-server kafka:9092 --describe --all-groups   # lag per group
```

Consumer groups: `netguard-analysis`, `netguard-flow-consumer` and `netguard-detection-consumer`.

Optional UI: `docker compose --profile tools up -d kafka-ui`, then open <http://127.0.0.1:8085>.

## 4. Check the database records

```bash
docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "
  select (select count(*) from core_networkflow) flows,
         (select count(*) from core_detection)   detections,
         (select count(*) from core_timewindow)  windows;"'
docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "
  select id, method, rule_id, type, severity, source_ip, detected_at_us from core_detection order by id desc limit 5;"'
```

## 5. REST API

The backend is at <http://127.0.0.1:8000/api/>. It is also reachable through the frontend proxy at <http://127.0.0.1:3000/api/>.

```bash
curl -s http://127.0.0.1:3000/api/health/
curl -s http://127.0.0.1:3000/api/flows/       | python3 -c 'import json,sys; print(json.load(sys.stdin)["count"])'
curl -s http://127.0.0.1:3000/api/detections/  | python3 -m json.tool | head -40
curl -s http://127.0.0.1:3000/api/detections/1/window/
```

## 6. Frontend

Open <http://127.0.0.1:3000>. The pages that show the imported data are:

- `/flows`: imported traffic.
- `/detections`: generated detections.
- `/detections/<id>`: one detection with its evidence.

## 7. End-to-end smoke test

```bash
scripts/e2e-smoke-test.sh                          # default: synscan.pcapng
scripts/e2e-smoke-test.sh path/to/other.pcapng     # another capture
SKIP_BROWSER=1 scripts/e2e-smoke-test.sh           # skip the headless-Chrome page check
```

The script brings the stack up and records the current Kafka end offsets and row counts. It then runs one importer instance and checks each boundary using only the changes caused by this import:

- The importer delivers all flows to `flows.normalized`.
- PostgreSQL gains the same number of flows.
- The analysis consumer group catches up and new `detections.created` messages appear.
- The new messages validate against `detection-event.v1`.
- The database gains one detection per message, and the consumer logs no rejections.
- Each Kafka detection is found field by field in `/api/detections/`, and its window start matches.
- The `/flows`, `/detections` and `/detections/<id>` pages render the same data in headless Chrome (`zenika/alpine-chrome`, pulled on first use).

The script is non-destructive: it never deletes data or writes to the database directly. It exits non-zero when any check fails.

## 8. Message contract notes (integration boundary)

- `detections.created` messages follow `contracts/kafka/detection-event.v1.schema.json`:
  - `method` is `RULE`, `STATISTICAL` or `ML`.
  - `timestamp` and `window_start` are RFC 3339 UTC strings, e.g. `2026-12-02T15:30:13.772Z`.
- The detection consumer validates each message against that schema and rejects timestamps without a timezone offset.
- A rejected message is logged as `Invalid Kafka message ... Offset=...` and skipped.
- When a database error occurs, neither consumer commits offsets. Each rewinds to the start of the failed batch and retries every 2 s, so nothing is lost while PostgreSQL is unavailable.

## 9. Stop

```bash
docker compose down        # keeps the postgres_data / kafka-data volumes (do NOT add -v unless you mean to wipe data)
```
