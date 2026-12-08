#!/usr/bin/env bash
# NetGuard NFR03 (scalability) integration test: two concurrent pcap-importer
# instances feeding the existing pipeline.
#
#   importer A ─┐
#               ├─> flows.normalized -> analysis -> detections.created
#   importer B ─┘        └─> backend-flow-consumer      └─> backend-detection-consumer
#                               -> PostgreSQL -> REST API (frontend nginx) -> frontend
#
# Uses the unmodified `pcap-importer` compose service: two `docker compose run`
# containers, each with its own input file and --dataset-id. Nothing is mocked,
# no data or volume is deleted; all checks are deltas against a baseline taken
# at the start, so the test can run on a database that already holds data.
#
# Usage (repository root, stack already up: `docker compose up -d`):
#   scripts/nfr03-parallel-importers.sh <capture-A> <capture-B> [evidence-dir]
#
# The two captures must have disjoint packet time ranges that do not overlap
# with flows already in the database (DB rows carry no dataset id, so rows are
# attributed to an importer by flow start time). See docs/NFR03.md for the
# prepared datasets used in the verification run.
#
# Isolated run (own containers, network and volumes next to the normal stack;
# see scripts/compose.nfr03-isolated.yaml):
#   export COMPOSE_PROJECT_NAME=netguard-nfr03 KAFKA_HOST_PORT=19094 \
#          COMPOSE_FILE=compose.yaml:compose.override.yaml:scripts/compose.nfr03-isolated.yaml \
#          FRONTEND_URL=http://127.0.0.1:13000
#   docker compose up -d --build && scripts/nfr03-parallel-importers.sh <A> <B> <evidence-dir>
#
# Env: TIMEOUT (seconds per wait, default 300), SKIP_BROWSER=1,
#      FRONTEND_URL (default http://127.0.0.1:3000), COMPOSE_PROJECT_NAME / COMPOSE_FILE
#      (honoured by docker compose; the project name also selects the backend image
#      used for JSON Schema validation), NETGUARD_TEST_USER / NETGUARD_TEST_PASSWORD
#      (API login, see scripts/test-auth.sh).
set -uo pipefail
cd "$(dirname "$0")/.."

A_FILE="${1:?capture A}"; B_FILE="${2:?capture B}"
EV="${3:-$(mktemp -d -t nfr03-XXXXXX)}"; mkdir -p "$EV"
TIMEOUT="${TIMEOUT:-300}"
FRONTEND_URL="${FRONTEND_URL:-http://127.0.0.1:3000}"
DC=(docker compose)
FAILS=0
step() { printf '\n== %s\n' "$*" | tee -a "$EV/summary.txt"; }
pass() { printf '  PASS  %s\n' "$*" | tee -a "$EV/summary.txt"; }
fail() { printf '  FAIL  %s\n' "$*" | tee -a "$EV/summary.txt"; FAILS=$((FAILS + 1)); }
info() { printf '  %s\n' "$*" | tee -a "$EV/summary.txt"; }
sql() { "${DC[@]}" exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "$0"' "$1"; }
offsets() {
  "${DC[@]}" exec -T kafka /opt/kafka/bin/kafka-get-offsets.sh --bootstrap-server kafka:9092 --topic "$1" \
    | awk -F: '{print $2"="$3}' | sort -n | xargs
}
sum_offsets() { local t=0 kv; for kv in $1; do t=$((t + ${kv#*=})); done; echo "$t"; }
# shellcheck source=scripts/test-auth.sh
source scripts/test-auth.sh
lag() {
  "${DC[@]}" exec -T kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server kafka:9092 \
    --describe --group "$1" 2>/dev/null | awk -v t="$2" '$2==t{s+=$6} END{print s+0}'
}
# read [start,end) of every partition of a topic: $1 topic, $2 start offsets, $3 end offsets, $4 extra args
read_range() {
  local kv p start end n
  for kv in $2; do
    p="${kv%%=*}"; start="${kv#*=}"; end="$(tr ' ' '\n' <<<"$3" | sed -n "s/^$p=//p")"
    n=$((end - start)); [[ "$n" -gt 0 ]] || continue
    "${DC[@]}" exec -T kafka /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server kafka:9092 \
      --topic "$1" --partition "$p" --offset "$start" --max-messages "$n" --timeout-ms 30000 $4 2>/dev/null \
      | sed "s/^/$p\t/"
  done
}

for f in "$A_FILE" "$B_FILE"; do [[ -f "$f" ]] || { echo "not found: $f"; exit 2; }; done
A_DIR="$(cd "$(dirname "$A_FILE")" && pwd)"; A_NAME="$(basename "$A_FILE")"
B_DIR="$(cd "$(dirname "$B_FILE")" && pwd)"; B_NAME="$(basename "$B_FILE")"
echo "evidence directory: $EV" | tee "$EV/summary.txt"

# ---------------------------------------------------------------------------
step "0. Stack state"
for svc in analysis backend backend-flow-consumer backend-detection-consumer frontend kafka postgres; do
  state="$("${DC[@]}" ps --format '{{.State}}' "$svc" 2>/dev/null)"
  [[ "$state" == "running" ]] && pass "$svc running" || { fail "$svc not running ($state)"; exit 1; }
done
ANALYSIS_CID="$("${DC[@]}" ps -q analysis)"
ANALYSIS_START="$(docker inspect -f '{{.State.StartedAt}} restarts={{.RestartCount}}' "$ANALYSIS_CID")"
info "analysis container: $ANALYSIS_START"
AUTH_DIR="$(mktemp -d)"; trap 'rm -rf "$AUTH_DIR"' EXIT
test_login "$AUTH_DIR" && pass "logged in to the API as '$TEST_USER'" || { fail "API login as '$TEST_USER' failed"; exit 1; }

step "Baseline"
FLOW_OFF0="$(offsets flows.normalized)"; DET_OFF0="$(offsets detections.created)"
DB_FLOWS0="$(sql 'select count(*) from core_networkflow')"; DB_DETS0="$(sql 'select count(*) from core_detection')"
T0="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
info "flows.normalized offsets:   $FLOW_OFF0"
info "detections.created offsets: $DET_OFF0"
info "db flows=$DB_FLOWS0 detections=$DB_DETS0  (t0=$T0)"
for g in netguard-analysis:flows.normalized netguard-flow-consumer:flows.normalized \
         netguard-detection-consumer:detections.created; do
  info "lag ${g%%:*} = $(lag "${g%%:*}" "${g#*:}")"
done

# ---------------------------------------------------------------------------
step "1. Start two importer instances concurrently"
run_importer() {  # $1 name, $2 dir, $3 file, $4 dataset id
  "${DC[@]}" --profile importer run --rm --no-deps --name "$1" -v "$2:/data/nfr03-$1:ro" \
    pcap-importer --log-format json pcap "/data/nfr03-$1/$3" --dataset-id "$4" --json \
    >"$EV/$1.report.json" 2>"$EV/$1.log"
  echo $? >"$EV/$1.exit"
}
cat >"$EV/commands.txt" <<EOF
docker compose --profile importer run --rm --no-deps --name nfr03-importer-a -v $A_DIR:/data/nfr03-nfr03-importer-a:ro pcap-importer --log-format json pcap /data/nfr03-nfr03-importer-a/$A_NAME --dataset-id nfr03-a --json
docker compose --profile importer run --rm --no-deps --name nfr03-importer-b -v $B_DIR:/data/nfr03-nfr03-importer-b:ro pcap-importer --log-format json pcap /data/nfr03-nfr03-importer-b/$B_NAME --dataset-id nfr03-b --json
EOF
run_importer nfr03-importer-a "$A_DIR" "$A_NAME" nfr03-a & PA=$!
run_importer nfr03-importer-b "$B_DIR" "$B_NAME" nfr03-b & PB=$!
info "launched A (pid $PA) and B (pid $PB) at $(date -u +%T.%3N)"

# timeline sampler: container state, CPU, cumulative flows.normalized offset
echo -e "utc\tA_running\tB_running\tA_cpu\tB_cpu\tflows_topic_total" >"$EV/timeline.tsv"
while kill -0 "$PA" 2>/dev/null || kill -0 "$PB" 2>/dev/null; do
  ts="$(date -u +%T.%3N)"
  ra="$(docker inspect -f '{{.State.Running}}' nfr03-importer-a 2>/dev/null || echo -)"
  rb="$(docker inspect -f '{{.State.Running}}' nfr03-importer-b 2>/dev/null || echo -)"
  cpu="$(docker stats --no-stream --format '{{.Name}} {{.CPUPerc}}' nfr03-importer-a nfr03-importer-b 2>/dev/null)"
  ca="$(awk '$1=="nfr03-importer-a"{print $2}' <<<"$cpu")"; cb="$(awk '$1=="nfr03-importer-b"{print $2}' <<<"$cpu")"
  echo -e "$ts\t$ra\t$rb\t${ca:--}\t${cb:--}\t$(sum_offsets "$(offsets flows.normalized)")" >>"$EV/timeline.tsv"
done
wait "$PA" "$PB"
column -t "$EV/timeline.tsv" | sed 's/^/    /' | tee -a "$EV/summary.txt"

# ---------------------------------------------------------------------------
step "2. Importer reports"
python3 -I - "$EV" <<'PY' | tee -a "$EV/summary.txt"; [[ "${PIPESTATUS[0]}" == 0 ]] || FAILS=$((FAILS + 1))
import json, sys
from datetime import datetime
ev = sys.argv[1]; ok = True; spans = {}
for n in ("nfr03-importer-a", "nfr03-importer-b"):
    code = open(f"{ev}/{n}.exit").read().strip()
    try:
        r = json.load(open(f"{ev}/{n}.report.json"))[0]
    except Exception as e:
        print(f"  FAIL  {n}: no report ({e}), exit={code}"); ok = False; continue
    k = r["kafka"]; spans[n] = (datetime.fromisoformat(r["started_at"]), datetime.fromisoformat(r["completed_at"]))
    good = code == "0" and r["status"].startswith("COMPLETED") and k["complete"] and k["delivered"] > 0
    print(f"  {'PASS' if good else 'FAIL'}  {n}: exit={code} status={r['status']} dataset_id={r['source']['dataset_id']} "
          f"packets={r['packets']['examined']} flows={r['flows']['normalized']} kafka={k['delivered']}/{k['produced']} "
          f"started={r['started_at']} completed={r['completed_at']} "
          f"({(spans[n][1]-spans[n][0]).total_seconds():.1f}s)")
    ok &= good
    json.dump({"delivered": k["delivered"], "dataset_id": r["source"]["dataset_id"]}, open(f"{ev}/{n}.kafka.json", "w"))
if len(spans) == 2:
    (a0, a1), (b0, b1) = spans.values()
    ov = (min(a1, b1) - max(a0, b0)).total_seconds()
    tot = (max(a1, b1) - min(a0, b0)).total_seconds()
    print(f"  {'PASS' if ov > 0 else 'FAIL'}  processing intervals overlap for {ov:.1f}s "
          f"(union {tot:.1f}s; A {(a1-a0).total_seconds():.1f}s, B {(b1-b0).total_seconds():.1f}s)")
    ok &= ov > 0
sys.exit(0 if ok else 1)
PY
DEL_A="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["delivered"])' "$EV/nfr03-importer-a.kafka.json" 2>/dev/null || echo 0)"
DEL_B="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["delivered"])' "$EV/nfr03-importer-b.kafka.json" 2>/dev/null || echo 0)"
SENT=$((DEL_A + DEL_B))

# ---------------------------------------------------------------------------
step "3. Kafka flows.normalized"
FLOW_OFF1="$(offsets flows.normalized)"
DELTA=$(( $(sum_offsets "$FLOW_OFF1") - $(sum_offsets "$FLOW_OFF0") ))
[[ "$DELTA" == "$SENT" ]] && pass "flows.normalized grew by $DELTA = A $DEL_A + B $DEL_B" \
  || fail "flows.normalized grew by $DELTA, importers delivered $SENT"
info "end offsets: $FLOW_OFF1"
read_range flows.normalized "$FLOW_OFF0" "$FLOW_OFF1" \
  "--property print.headers=true --property print.timestamp=true" >"$EV/kafka_flows.tsv"
docker run --rm -i -v "$(pwd)/contracts/kafka:/c:ro" "${COMPOSE_PROJECT_NAME:-netguard}-backend-flow-consumer" python -c '
import json, sys, collections
from jsonschema import Draft202012Validator, FormatChecker
v = Draft202012Validator(json.load(open("/c/flow-event.v1.schema.json")), format_checker=FormatChecker())
per = collections.Counter(); bad = 0; rng = {}; seq = collections.defaultdict(list); first = {}; last = {}
for line in sys.stdin:
    part, ts, headers, value = line.rstrip("\n").split("\t", 3)
    h = dict(x.split(":", 1) for x in headers.split(","))
    ds = h["netguard-dataset-id"]; ev = json.loads(value)
    bad += any(True for _ in v.iter_errors(ev)); per[ds] += 1
    lo, hi = rng.get(ds, (ev["start_time"], ev["start_time"]))
    rng[ds] = (min(lo, ev["start_time"]), max(hi, ev["start_time"]))
    seq[part].append(ds); ts = int(ts.split(":")[1]); first[ds] = min(first.get(ds, ts), ts); last[ds] = max(last.get(ds, ts), ts)
print("  messages per dataset (Kafka header netguard-dataset-id):", dict(per))
print("  invalid FlowEvent v1 messages:", bad)
for ds, (lo, hi) in sorted(rng.items()): print(f"  {ds}: flow start_time range {lo} .. {hi}")
import datetime as d
for ds in sorted(first): print(f"  {ds}: producer CreateTime {d.datetime.utcfromtimestamp(first[ds]/1e3).time()} .. {d.datetime.utcfromtimestamp(last[ds]/1e3).time()}")
A, B = "nfr03-a", "nfr03-b"
for p in sorted(seq):
    s = seq[p]; sw = sum(1 for a, b in zip(s, s[1:]) if a != b); ca = s.count(A); cb = s.count(B)
    print(f"  partition {p}: {len(s)} msgs, A={ca} B={cb}, dataset switches in offset order={sw}")
print("RANGES " + json.dumps({k: list(v) for k, v in rng.items()}))
sys.exit(1 if bad else 0)' <"$EV/kafka_flows.tsv" >"$EV/kafka_flows_summary.txt"; RC=$?
sed -n 's/^RANGES //p' "$EV/kafka_flows_summary.txt" >"$EV/ranges.json"
grep -v '^RANGES ' "$EV/kafka_flows_summary.txt" | tee -a "$EV/summary.txt"
[[ "$RC" == 0 ]] && pass "all new flows.normalized messages validate against flow-event.v1" \
  || fail "invalid flow-event.v1 messages"
grep -q "nfr03-a': $DEL_A" "$EV/kafka_flows_summary.txt" && grep -q "nfr03-b': $DEL_B" "$EV/kafka_flows_summary.txt" \
  && pass "Kafka holds exactly A=$DEL_A and B=$DEL_B messages (by dataset header)" \
  || fail "per-dataset Kafka counts differ from importer reports"

# ---------------------------------------------------------------------------
step "4. Backend flow consumer persistence"
for _ in $(seq 1 "$TIMEOUT"); do
  DB_FLOW_DELTA=$(( $(sql 'select count(*) from core_networkflow') - DB_FLOWS0 ))
  [[ "$DB_FLOW_DELTA" -ge "$SENT" ]] && break; sleep 1
done
[[ "$DB_FLOW_DELTA" == "$SENT" ]] && pass "core_networkflow +$DB_FLOW_DELTA rows (= A+B delivered)" \
  || fail "core_networkflow +$DB_FLOW_DELTA rows, expected $SENT"
for ds in nfr03-a nfr03-b; do
  read -r lo hi < <(python3 -c 'import json,sys;r=json.load(open(sys.argv[1]))[sys.argv[2]];print(*r)' "$EV/ranges.json" "$ds")
  n="$(sql "select count(*) from core_networkflow where start_timestamp_us between '$lo' and '$hi'")"
  exp=$([[ $ds == nfr03-a ]] && echo "$DEL_A" || echo "$DEL_B")
  [[ "$n" -ge "$exp" ]] && pass "rows in $ds time range [$lo .. $hi]: $n (>= $exp delivered)" \
    || fail "rows in $ds time range: $n, expected >= $exp"
done
info "flow-consumer lag = $(lag netguard-flow-consumer flows.normalized)"
"${DC[@]}" logs --since "$T0" backend-flow-consumer >"$EV/backend-flow-consumer.log" 2>&1
n="$(grep -cE 'Invalid Kafka message|Database error|Traceback' "$EV/backend-flow-consumer.log")"
[[ "$n" == 0 ]] && pass "flow consumer: no invalid-message/database errors since t0" || fail "flow consumer logged $n errors"

# ---------------------------------------------------------------------------
step "5. Analysis consumes both datasets and publishes detections"
for _ in $(seq 1 "$TIMEOUT"); do L="$(lag netguard-analysis flows.normalized)"; [[ "$L" == 0 ]] && break; sleep 1; done
[[ "$L" == 0 ]] && pass "netguard-analysis lag on flows.normalized = 0" || fail "netguard-analysis lag = $L"
ANALYSIS_NOW="$(docker inspect -f '{{.State.StartedAt}} restarts={{.RestartCount}} running={{.State.Running}}' "$ANALYSIS_CID")"
[[ "$ANALYSIS_NOW" == "$ANALYSIS_START running=true" ]] && pass "analysis container same instance, no restart ($ANALYSIS_NOW)" \
  || fail "analysis container changed: before '$ANALYSIS_START' now '$ANALYSIS_NOW'"
"${DC[@]}" logs --since "$T0" analysis >"$EV/analysis.log" 2>&1
n="$(grep -cE 'error|Error|Traceback' "$EV/analysis.log")"
[[ "$n" == 0 ]] && pass "analysis: no errors logged since t0" || fail "analysis logged $n error lines (see analysis.log)"
prev=-1
for _ in $(seq 1 "$TIMEOUT"); do
  DET_OFF1="$(offsets detections.created)"; DD=$(( $(sum_offsets "$DET_OFF1") - $(sum_offsets "$DET_OFF0") ))
  [[ "$DD" == "$prev" ]] && break; prev="$DD"; sleep 5
done
[[ "$DD" -gt 0 ]] && pass "detections.created grew by $DD" || fail "no detections produced"
read_range detections.created "$DET_OFF0" "$DET_OFF1" "" | cut -f2- >"$EV/kafka_detections.jsonl"
docker run --rm -i -v "$(pwd)/contracts/kafka:/c:ro" "${COMPOSE_PROJECT_NAME:-netguard}-backend-detection-consumer" python -c '
import json, sys
from jsonschema import Draft202012Validator, FormatChecker
v = Draft202012Validator(json.load(open("/c/detection-event.v1.schema.json")), format_checker=FormatChecker())
sys.exit(1 if sum(any(True for _ in v.iter_errors(json.loads(l))) for l in sys.stdin) else 0)' <"$EV/kafka_detections.jsonl" \
  && pass "all $DD detections validate against detection-event.v1" || fail "invalid detection-event.v1 messages"
python3 -I - "$EV" <<'PY' | tee -a "$EV/summary.txt"
import json, sys, collections
from datetime import datetime, timedelta
ev = sys.argv[1]; rng = json.load(open(f"{ev}/ranges.json"))
P = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))
c = collections.Counter()
for l in open(f"{ev}/kafka_detections.jsonl"):
    d = json.loads(l); t = P(d["window_start"]) + timedelta(seconds=d["duration_seconds"])  # triggering flow start
    src = next((ds for ds, (lo, hi) in rng.items() if P(lo) <= t <= P(hi)), "outside-both")
    c[(src, d["rule_id"], d["method"], d["duration_seconds"])] += 1
print("  detections by triggering dataset (flow time = window_start + duration), rule, method, window:")
for k, v in sorted(c.items()): print(f"    {k}: {v}")
PY

# ---------------------------------------------------------------------------
step "6. Backend detection consumer persistence"
for _ in $(seq 1 "$TIMEOUT"); do
  DB_DET_DELTA=$(( $(sql 'select count(*) from core_detection') - DB_DETS0 )); [[ "$DB_DET_DELTA" -ge "$DD" ]] && break; sleep 1
done
[[ "$DB_DET_DELTA" == "$DD" ]] && pass "core_detection +$DB_DET_DELTA rows (= Kafka messages)" \
  || fail "core_detection +$DB_DET_DELTA rows, expected $DD"
"${DC[@]}" logs --since "$T0" backend-detection-consumer >"$EV/backend-detection-consumer.log" 2>&1
n="$(grep -cE 'Invalid Kafka message|Database error|Traceback' "$EV/backend-detection-consumer.log")"
[[ "$n" == 0 ]] && pass "detection consumer: no errors since t0" || fail "detection consumer logged $n errors"

# ---------------------------------------------------------------------------
step "7. REST API (through frontend nginx)"
DB_FLOWS1="$(sql 'select count(*) from core_networkflow')"; DB_DETS1="$(sql 'select count(*) from core_detection')"
api_get "$FRONTEND_URL/api/flows/" -o "$EV/api_flows.json"; api_get "$FRONTEND_URL/api/detections/" -o "$EV/api_detections.json"
AF="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["count"])' "$EV/api_flows.json")"
AD="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["count"])' "$EV/api_detections.json")"
[[ "$AF" == "$DB_FLOWS1" ]] && pass "/api/flows/ count $AF == db" || fail "/api/flows/ count $AF != db $DB_FLOWS1"
[[ "$AD" == "$DB_DETS1" ]] && pass "/api/detections/ count $AD == db" || fail "/api/detections/ count $AD != db $DB_DETS1"
api_get "$FRONTEND_URL/api/detections/?detected_at_from=$T0" -o "$EV/api_detections_since_t0.json" 2>/dev/null || true

# ---------------------------------------------------------------------------
step "8. Frontend rendering (headless Chrome)"
if [[ "${SKIP_BROWSER:-0}" == 1 ]]; then info "NOT RUN (SKIP_BROWSER=1)"; else
  render_page /flows >"$EV/frontend_flows.txt"; render_page /detections >"$EV/frontend_detections.txt"
  grep -q "Flow count: $DB_FLOWS1" "$EV/frontend_flows.txt" && pass "/flows shows 'Flow count: $DB_FLOWS1'" \
    || fail "/flows does not show 'Flow count: $DB_FLOWS1'"
  grep -q "Server count: $DB_DETS1" "$EV/frontend_detections.txt" && pass "/detections shows 'Server count: $DB_DETS1'" \
    || fail "/detections does not show 'Server count: $DB_DETS1'"
fi

if [[ "$FAILS" == 0 ]]; then step "RESULT: PASSED"; else step "RESULT: FAILED ($FAILS checks)"; exit 1; fi
