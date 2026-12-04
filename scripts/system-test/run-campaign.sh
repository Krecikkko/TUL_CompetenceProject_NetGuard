#!/usr/bin/env bash
# The complete system test campaign on the isolated stack (about 2 hours):
#   scripts/system-test/run-campaign.sh [evidence-dir] [stage ...]
# Stages: defects functional quality resilience security parallel performance capacity
# Needs Docker, Python 3.12+ and .env. "parallel" also needs the two captures described in docs/NFR03.md.
# The images are built once, at the start. A failing stage does not stop the following ones; the exit code is 1 if any
# stage failed. The stage "defects" reproduces known defects and fails as long as they exist.
set -uo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"; cd "$NETGUARD_ROOT"
EV="${1:-test-results/campaign}"; shift || true
[[ $# -gt 0 ]] || set -- defects functional quality resilience security parallel performance capacity
mkdir -p "$EV"; EV="$(cd "$EV" && pwd)"
VENV="${VENV:-$NETGUARD_ROOT/.venv}"; export PYTHONDONTWRITEBYTECODE=1
[[ -x "$VENV/bin/python" ]] || python3 -m venv "$VENV" || exit 2
"$VENV/bin/python" -m pip install -q -r scripts/system-test/requirements.txt || exit 2
"$VENV/bin/python" -m playwright install chromium >/dev/null || exit 2
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
"$VENV/bin/python" scripts/system-test/fixtures.py "$WORK/fx" >/dev/null || exit 2
cp "$WORK/fx/manifest.json" "$EV/"
T=scripts/system-test; PY="$VENV/bin/python"; FAILED=()
"$T/stack.sh" build || exit 2
{ echo "commit $(git rev-parse HEAD)"; docker image ls --no-trunc --format '{{.Repository}} {{.ID}}' | grep "^$COMPOSE_PROJECT_NAME-" | sort; } >"$EV/images.txt"
fresh() { NO_BUILD=1 "$T/stack.sh" fresh >"$WORK/stack.log" 2>&1 || { tail -20 "$WORK/stack.log"; return 1; }; }
# One analysis instance: flows of one dataset are spread over all partitions, so several instances would each see
# only a part of the traffic. Storing flows does not depend on other flows and can be scaled.
scaled() { export ANALYSIS_REPLICAS=1 FLOW_CONSUMER_REPLICAS=6 DETECTION_CONSUMER_REPLICAS=1; }
stage() {
  case "$1" in
    defects) scripts/test-modules.sh known-defects ;;
    functional|quality|resilience|security) fresh && "$PY" "$T/$1.py" "$WORK/fx" "$EV" ;;
    performance) ( scaled
      # Three runs are needed to pass. A valid run that fails is conclusive, so the remaining ones are left out.
      rc=0
      for i in 1 2 3; do
        fresh && "$PY" "$T/performance.py" "$EV" "performance-run$i" --warmup 75 --drain-timeout 60 >/dev/null || exit 1
        "$PY" - "$EV/performance-run$i.json" <<'P' || { [[ $? == 3 ]] && rc=1 || exit 1; }
import json, sys
r = json.load(open(sys.argv[1]))
print(r["name"], "valid", r["valid_run"], r["stages_sustained"], "NFR01", r["nfr01_sustained"], "latency", r["latency_s_acceptance_to_detection"])
sys.exit(3 if not r["valid_run"] else 0 if r["nfr01_sustained"] and r["nfr02_p95_le_3s"] else 1)
P
      done
      exit $rc ) ;;
    capacity) ( scaled; fresh && mkdir -p "$WORK/capacity" && "$PY" "$T/importer_capacity.py" "$WORK/capacity" "$EV" ) ;;
    parallel) [[ -f data/nfr03/bigFlows-part1.pcap ]] || { echo "missing data/nfr03 captures"; return 1; }
      fresh && TIMEOUT=600 scripts/nfr03-parallel-importers.sh data/nfr03/bigFlows-part1.pcap data/nfr03/bigFlows-part2.pcap "$EV/parallel" ;;
    *) echo "unknown stage: $1"; return 2 ;;
  esac
}
for s in "$@"; do
  echo "=== $s"; t0=$SECONDS
  stage "$s" 2>&1 | tee "$EV/$s.log"
  [[ "${PIPESTATUS[0]}" == 0 ]] && rc=passed || { rc=failed; FAILED+=("$s"); }
  echo "$s $rc $((SECONDS - t0)) s" | tee -a "$EV/durations.txt"
done
[[ ${#FAILED[@]} == 0 ]] && echo "ALL STAGES PASSED" || { echo "STAGES WITH FAILURES: ${FAILED[*]}"; exit 1; }
