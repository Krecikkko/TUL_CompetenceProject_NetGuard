#!/usr/bin/env bash
# The complete system test campaign on the isolated stack (about 3 hours):
#   scripts/system-test/run-campaign.sh [evidence-dir] [stage ...]
# Stages: functional quality resilience security performance capacity parallel
# Needs Docker, Python 3.12+ and .env. "parallel" also needs the two captures described in docs/NFR03.md.
# A failing stage does not stop the following ones; the exit code is 1 if any stage failed.
set -uo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"; cd "$NETGUARD_ROOT"
EV="${1:-test-results/campaign}"; shift || true
[[ $# -gt 0 ]] || set -- functional quality resilience security performance capacity parallel
mkdir -p "$EV"; EV="$(cd "$EV" && pwd)"
VENV="${VENV:-$NETGUARD_ROOT/.venv}"; export PYTHONDONTWRITEBYTECODE=1
[[ -x "$VENV/bin/python" ]] || python3 -m venv "$VENV" || exit 2
"$VENV/bin/python" -m pip install -q -r scripts/system-test/requirements.txt || exit 2
"$VENV/bin/python" -m playwright install chromium >/dev/null || exit 2
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
"$VENV/bin/python" scripts/system-test/fixtures.py "$WORK/fx" >/dev/null || exit 2
cp "$WORK/fx/manifest.json" "$EV/"
T=scripts/system-test; PY="$VENV/bin/python"; FAILED=()
fresh() { "$T/stack.sh" fresh >"$WORK/stack.log" 2>&1 || { tail -20 "$WORK/stack.log"; return 1; }; }
scaled() { export ANALYSIS_REPLICAS=6 FLOW_CONSUMER_REPLICAS=6 DETECTION_CONSUMER_REPLICAS=1; }
stage() {
  case "$1" in
    functional|quality|resilience|security) fresh && "$PY" "$T/$1.py" "$WORK/fx" "$EV" ;;
    performance) ( scaled; rc=0
      for i in 1 2 3; do fresh && "$PY" "$T/performance.py" "$EV" "performance-run$i" --warmup 75 --drain-timeout 60 >/dev/null || rc=1; done
      "$PY" - "$EV" <<'P' || rc=1
import glob, json, sys
runs = [json.load(open(f)) for f in sorted(glob.glob(sys.argv[1] + "/performance-run*.json"))]
for r in runs:
    print(r["name"], "valid", r["valid_run"], r["stages_sustained"], "NFR01", r["nfr01_sustained"], "p95", r["latency_s_acceptance_to_detection"].get("p95"))
sys.exit(not (runs and all(r["nfr01_sustained"] and r["nfr02_p95_le_3s"] for r in runs)))
P
      exit $rc ) ;;
    capacity) ( scaled; fresh && mkdir -p "$WORK/capacity" && "$PY" "$T/importer_capacity.py" "$WORK/capacity" "$EV" ) ;;
    parallel) [[ -f data/nfr03/bigFlows-part1.pcap ]] || { echo "missing data/nfr03 captures"; return 1; }
      fresh && TIMEOUT=1200 scripts/nfr03-parallel-importers.sh data/nfr03/bigFlows-part1.pcap data/nfr03/bigFlows-part2.pcap "$EV/parallel" ;;
    *) echo "unknown stage: $1"; return 2 ;;
  esac
}
for s in "$@"; do
  echo "=== $s"
  stage "$s" 2>&1 | tee "$EV/$s.log"
  [[ "${PIPESTATUS[0]}" == 0 ]] || FAILED+=("$s")
done
[[ ${#FAILED[@]} == 0 ]] && echo "ALL STAGES PASSED" || { echo "STAGES WITH FAILURES: ${FAILED[*]}"; exit 1; }
