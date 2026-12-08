#!/usr/bin/env bash
# NetGuard single-importer end-to-end smoke test.
#
#   PCAP -> pcap-importer -> flows.normalized -> analysis -> detections.created
#        -> backend consumers -> PostgreSQL -> REST API (via frontend nginx) -> frontend
#
# Runs against the real Docker Compose stack; nothing is mocked and nothing is
# written to the database directly. It is non-destructive: it records the
# current Kafka end offsets and row counts first and checks only the deltas
# produced by this import, so it can run on a database that already has data.
# (Importing the same capture again re-inserts its flows; flow de-duplication
# is a deferred item, not part of this test.)
#
# Usage (from the repository root):
#   scripts/e2e-smoke-test.sh [path/to/capture.pcapng]
# Default capture: modules/pcap-importer/tests/data/pcap/synscan.pcapng
#
# Env: TIMEOUT (seconds per wait, default 120), SKIP_BROWSER=1 to skip the
# headless-Chrome rendering check, FRONTEND_URL (default http://127.0.0.1:3000),
# NETGUARD_TEST_USER / NETGUARD_TEST_PASSWORD (API login, see scripts/test-auth.sh).
set -euo pipefail

cd "$(dirname "$0")/.."

DATASET="${1:-modules/pcap-importer/tests/data/pcap/synscan.pcapng}"
TIMEOUT="${TIMEOUT:-120}"
FRONTEND_URL="${FRONTEND_URL:-http://127.0.0.1:3000}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

DC=(docker compose)
FAILS=0
step() { printf '\n== %s\n' "$*"; }
pass() { printf '  PASS  %s\n' "$*"; }
fail() { printf '  FAIL  %s\n' "$*"; FAILS=$((FAILS + 1)); }
die()  { fail "$*"; printf '\nRESULT: FAILED\n'; exit 1; }
# shellcheck source=scripts/test-auth.sh
source scripts/test-auth.sh

[[ -f "$DATASET" ]] || die "dataset not found: $DATASET"
DATASET_DIR="$(cd "$(dirname "$DATASET")" && pwd)"
DATASET_NAME="$(basename "$DATASET")"

sql() {
  "${DC[@]}" exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "$0"' "$1"
}
# "p0=o0 p1=o1 ..." end offsets of a topic
offsets() {
  "${DC[@]}" exec -T kafka /opt/kafka/bin/kafka-get-offsets.sh \
    --bootstrap-server kafka:9092 --topic "$1" | awk -F: '{print $2"="$3}' | sort -n | xargs
}
sum_offsets() { local t=0 kv; for kv in $1; do t=$((t + ${kv#*=})); done; echo "$t"; }

# ---------------------------------------------------------------------------
step "0. Stack up (docker compose up -d --build)"
"${DC[@]}" up -d --build >"$WORK/up.log" 2>&1 || { cat "$WORK/up.log"; die "compose up failed"; }
for _ in $(seq 1 "$TIMEOUT"); do
  curl -fsS "$FRONTEND_URL/api/health/" >/dev/null 2>&1 && break
  sleep 1
done
curl -fsS "$FRONTEND_URL/api/health/" >/dev/null || die "backend health not reachable through frontend proxy"
for svc in analysis backend backend-flow-consumer backend-detection-consumer frontend kafka postgres; do
  state="$("${DC[@]}" ps --format '{{.State}}' "$svc" 2>/dev/null || true)"
  [[ "$state" == "running" ]] && pass "$svc running" || die "$svc is not running (state='$state')"
done
test_login "$WORK" && pass "logged in to the API as '$TEST_USER'" || die "API login as '$TEST_USER' failed"

# ---------------------------------------------------------------------------
step "Baseline (current offsets and row counts)"
FLOW_OFF0="$(offsets flows.normalized)"
DET_OFF0="$(offsets detections.created)"
DB_FLOWS0="$(sql 'select count(*) from core_networkflow')"
DB_DETS0="$(sql 'select count(*) from core_detection')"
echo "  flows.normalized end offsets:   $FLOW_OFF0"
echo "  detections.created end offsets: $DET_OFF0"
echo "  db: flows=$DB_FLOWS0 detections=$DB_DETS0"

# ---------------------------------------------------------------------------
step "1-3. Import $DATASET_NAME with one pcap-importer instance -> flows.normalized"
"${DC[@]}" --profile importer run --rm -v "$DATASET_DIR:/data/smoke:ro" \
  pcap-importer pcap "/data/smoke/$DATASET_NAME" >"$WORK/import.log" 2>&1 || {
  cat "$WORK/import.log"; die "importer exited non-zero"; }
grep -E '^\[|flows imported|packets:|flows:|kafka:' "$WORK/import.log" | sed 's/^/  /'
grep -q '^\[COMPLETED\]' "$WORK/import.log" && pass "importer status COMPLETED" || fail "importer did not report COMPLETED"
DELIVERED="$(sed -nE 's/.*kafka: topic=flows\.normalized.* delivered=([0-9]+)\/([0-9]+).*/\1 \2/p' "$WORK/import.log")"
read -r SENT TOTAL <<<"${DELIVERED:-0 -1}"
[[ "$SENT" -gt 0 && "$SENT" == "$TOTAL" ]] && pass "importer delivered $SENT/$TOTAL normalized flows" \
  || die "importer delivery incomplete ($SENT/$TOTAL)"
FLOW_TOPIC_DELTA=$(( $(sum_offsets "$(offsets flows.normalized)") - $(sum_offsets "$FLOW_OFF0") ))
[[ "$FLOW_TOPIC_DELTA" == "$SENT" ]] && pass "flows.normalized grew by $FLOW_TOPIC_DELTA messages" \
  || fail "flows.normalized grew by $FLOW_TOPIC_DELTA, expected $SENT"

# ---------------------------------------------------------------------------
step "8a. Backend flow consumer persists the flows"
for _ in $(seq 1 "$TIMEOUT"); do
  DB_FLOW_DELTA=$(( $(sql 'select count(*) from core_networkflow') - DB_FLOWS0 ))
  [[ "$DB_FLOW_DELTA" -ge "$SENT" ]] && break
  sleep 1
done
[[ "$DB_FLOW_DELTA" == "$SENT" ]] && pass "core_networkflow +$DB_FLOW_DELTA rows (= delivered)" \
  || fail "core_networkflow +$DB_FLOW_DELTA rows, expected $SENT"

# ---------------------------------------------------------------------------
step "4-6. Analysis consumes flows and publishes detections.created"
lag="?"
for _ in $(seq 1 "$TIMEOUT"); do
  lag="$("${DC[@]}" exec -T kafka /opt/kafka/bin/kafka-consumer-groups.sh --bootstrap-server kafka:9092 \
    --describe --group netguard-analysis 2>/dev/null | awk '$2=="flows.normalized"{s+=$6} END{print s+0}')"
  [[ "$lag" == "0" ]] && break
  sleep 1
done
[[ "$lag" == "0" ]] && pass "analysis consumer group lag on flows.normalized = 0" \
  || fail "analysis consumer group lag = $lag"
prev=-1
for _ in $(seq 1 "$TIMEOUT"); do   # wait until the topic stops growing
  DET_OFF1="$(offsets detections.created)"
  DET_TOPIC_DELTA=$(( $(sum_offsets "$DET_OFF1") - $(sum_offsets "$DET_OFF0") ))
  [[ "$DET_TOPIC_DELTA" -gt 0 && "$DET_TOPIC_DELTA" == "$prev" ]] && break
  prev="$DET_TOPIC_DELTA"; sleep 3
done
[[ "$DET_TOPIC_DELTA" -gt 0 ]] && pass "detections.created grew by $DET_TOPIC_DELTA messages" \
  || die "analysis published no detections for this dataset"

# Read exactly the new detection messages, partition by partition.
: >"$WORK/kafka_detections.jsonl"
for kv in $DET_OFF0; do
  p="${kv%%=*}"; start="${kv#*=}"
  end="$(tr ' ' '\n' <<<"$DET_OFF1" | sed -n "s/^$p=//p")"
  n=$(( end - start )); [[ "$n" -gt 0 ]] || continue
  "${DC[@]}" exec -T kafka /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server kafka:9092 \
    --topic detections.created --partition "$p" --offset "$start" --max-messages "$n" \
    --timeout-ms 15000 2>/dev/null >>"$WORK/kafka_detections.jsonl"
done
echo "  sample message: $(head -n1 "$WORK/kafka_detections.jsonl")"
docker run --rm -i -v "$(pwd)/contracts/kafka:/c:ro" netguard-backend-detection-consumer python -c '
import json, sys
from jsonschema import Draft202012Validator, FormatChecker
v = Draft202012Validator(json.load(open("/c/detection-event.v1.schema.json")), format_checker=FormatChecker())
bad = 0
for line in sys.stdin:
    errs = list(v.iter_errors(json.loads(line)))
    bad += bool(errs)
    for e in errs[:1]: print("   ", e.message)
sys.exit(1 if bad else 0)' <"$WORK/kafka_detections.jsonl" \
  && pass "all $DET_TOPIC_DELTA new messages validate against detection-event.v1" \
  || fail "some detection messages violate detection-event.v1"

# ---------------------------------------------------------------------------
step "7-8b. Backend detection consumer persists the detections"
for _ in $(seq 1 "$TIMEOUT"); do
  DB_DET_DELTA=$(( $(sql 'select count(*) from core_detection') - DB_DETS0 ))
  [[ "$DB_DET_DELTA" -ge "$DET_TOPIC_DELTA" ]] && break
  sleep 1
done
[[ "$DB_DET_DELTA" == "$DET_TOPIC_DELTA" ]] && pass "core_detection +$DB_DET_DELTA rows (= Kafka messages)" \
  || fail "core_detection +$DB_DET_DELTA rows, expected $DET_TOPIC_DELTA"
REJECTS="$("${DC[@]}" logs --since 10m backend-detection-consumer 2>&1 | grep -c 'Invalid Kafka message' || true)"
[[ "$REJECTS" == "0" ]] && pass "detection consumer logged no invalid-message rejections (last 10m)" \
  || fail "detection consumer logged $REJECTS invalid-message rejections (last 10m)"

# ---------------------------------------------------------------------------
step "9. REST API (through the frontend nginx proxy) returns the stored records"
api_get "$FRONTEND_URL/api/flows/" -o "$WORK/api_flows.json"
api_get "$FRONTEND_URL/api/detections/" -o "$WORK/api_detections.json"
DB_FLOWS1="$(sql 'select count(*) from core_networkflow')"
DB_DETS1="$(sql 'select count(*) from core_detection')"
python3 - "$WORK" "$DB_FLOWS1" "$DB_DETS1" "$FRONTEND_URL" <<'PY' || FAILS=$((FAILS + 1))
import json, os, sys, urllib.request
from datetime import datetime
work, db_flows, db_dets, base = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
flows = json.load(open(f"{work}/api_flows.json"))
dets = json.load(open(f"{work}/api_detections.json"))
kafka = [json.loads(l) for l in open(f"{work}/kafka_detections.jsonl") if l.strip()]
ok = True
def check(cond, msg):
    global ok
    print(("  PASS  " if cond else "  FAIL  ") + msg); ok &= bool(cond)
check(flows["count"] == db_flows, f"/api/flows/ count {flows['count']} == db {db_flows}")
check(dets["count"] == db_dets, f"/api/detections/ count {dets['count']} == db {db_dets}")
ts = lambda s: datetime.fromisoformat(s)
def key(d):  # identity of a detection across Kafka message and API record
    return (d["rule_id"], d["method"], d["type"], d["severity"], d["src_ip"], d["dst_ip"],
            ts(d["timestamp"]), json.dumps({f["name"]: f["value"] for f in d["features"]}, sort_keys=True))
api_keys = {}
for r in dets["results"]:
    k = (r["rule_id"], r["method"], r["type"], r["severity"], r["source_ip"], r["destination_ip"],
         ts(r["detected_at_us"]), json.dumps(r["key_feature_values"], sort_keys=True))
    api_keys.setdefault(k, r)
matched = [(m, api_keys.get(key(m))) for m in kafka]
hits = [(m, r) for m, r in matched if r]
check(len(hits) == len(kafka), f"{len(hits)}/{len(kafka)} Kafka detections found field-for-field in the API")
if hits:
    m, r = hits[-1]
    req = urllib.request.Request(f"{base}/api/detections/{r['id']}/window/",
                                 headers={"Cookie": f"sessionid={os.environ['NETGUARD_SESSION']}"})
    win = json.load(urllib.request.urlopen(req))
    check(ts(win["start_timestamp_us"]) == ts(m["window_start"]),
          f"detection {r['id']} window start {win['start_timestamp_us']} == Kafka window_start {m['window_start']}")
    print(f"  evidence: kafka={json.dumps(m)}")
    print(f"  evidence: api  ={json.dumps(r)}")
    open(f"{work}/sample_id", "w").write(str(r["id"]))
    open(f"{work}/sample_rule", "w").write(r["rule_id"])
    open(f"{work}/sample_explanation", "w").write(r["explanation"])
sys.exit(0 if ok else 1)
PY

# ---------------------------------------------------------------------------
step "10. Frontend renders the data (headless Chrome against $FRONTEND_URL)"
if [[ "${SKIP_BROWSER:-0}" == "1" ]]; then
  echo "  NOT RUN (SKIP_BROWSER=1)"
else
  page="$(render_page /flows)"
  grep -q "Flow count: $DB_FLOWS1" <<<"$page" && pass "/flows shows 'Flow count: $DB_FLOWS1'" \
    || fail "/flows does not show 'Flow count: $DB_FLOWS1'"
  page="$(render_page /detections)"
  grep -q "Server count: $DB_DETS1" <<<"$page" && pass "/detections shows 'Server count: $DB_DETS1'" \
    || fail "/detections does not show 'Server count: $DB_DETS1'"
  if [[ -f "$WORK/sample_id" ]]; then
    id="$(cat "$WORK/sample_id")"; rule="$(cat "$WORK/sample_rule")"; expl="$(cut -c1-40 "$WORK/sample_explanation")"
    page="$(render_page "/detections/$id")"
    grep -qF "$rule" <<<"$page" && grep -qF "$expl" <<<"$page" \
      && pass "/detections/$id shows rule '$rule' and its explanation" \
      || fail "/detections/$id does not show rule '$rule' / explanation"
  fi
fi

# ---------------------------------------------------------------------------
if [[ "$FAILS" == "0" ]]; then printf '\nRESULT: PASSED\n'; else printf '\nRESULT: FAILED (%d checks)\n' "$FAILS"; exit 1; fi
