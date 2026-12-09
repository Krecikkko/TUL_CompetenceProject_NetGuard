#!/usr/bin/env bash
# The system test campaign on the isolated stack:
#   scripts/system-test/run-campaign.sh [evidence-dir] [stage ...]
# Stages (default: all except performance):
#   defects        reproductions of open analysis defects (fails while they exist)
#   functional     TC-001 ... TC-020, TC-035, TC-036 on the labelled flow fixtures of fixtures.py
#   scenarios      every PCAP scenario of scenarios.json (scenario.py all)
#   scenario:NAME  one PCAP scenario, e.g. scenario:synscan (list: scenario.py --list)
#   quality        TC-011, TC-012, TC-034: rule-based vs statistical on the labelled fixtures
#   security       TC-027 ... TC-032, TC-037 (invalid Kafka messages)
#   resilience     the representative failure: analysis killed during a PCAP import (scenario "resilience")
#   resilience-extended  TC-024, TC-025, EXP-01, EXP-02 under synthetic load
#   parallel       NFR03: one capture split over two concurrent importers (scenario "multi-importer")
#   perf-diagnostic  short NFR01/NFR02 check: bigFlows.pcap once through 3 concurrent importers
#   performance    the formal NFR01/NFR02 run: 4 importers re-import bigFlows.pcap for 300 s (about 15 min)
#   capacity       importer-only publication capacity on a 1.5-million-flow file (importer optimisation evidence)
# Needs Docker, Python 3.12+, .env and the captures of docs/testing/TEST_DATA_MANIFEST.md. Images are built once, at
# the start; every stage starts on an empty isolated stack. A failing stage does not stop the following ones; the exit
# code is 1 if any stage failed.
set -uo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"; cd "$NETGUARD_ROOT"
EV="${1:-test-results/campaign}"; shift || true
[[ $# -gt 0 ]] || set -- defects functional scenarios quality security resilience parallel perf-diagnostic
mkdir -p "$EV"; EV="$(cd "$EV" && pwd)"
VENV="${VENV:-$NETGUARD_ROOT/.venv}"; export PYTHONDONTWRITEBYTECODE=1
[[ -x "$VENV/bin/python" ]] || python3 -m venv "$VENV" || exit 2
"$VENV/bin/python" -m pip install -q -r scripts/system-test/requirements.txt || exit 2
[[ " $* " == *" functional "* ]] && { "$VENV/bin/python" -m playwright install chromium >/dev/null || exit 2; }
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
"$VENV/bin/python" scripts/system-test/fixtures.py "$WORK/fx" >/dev/null || exit 2
cp "$WORK/fx/manifest.json" "$EV/"
T=scripts/system-test; PY="$VENV/bin/python"; FAILED=()
"$T/stack.sh" build || exit 2
{ echo "commit $(git rev-parse HEAD)"; docker image ls --no-trunc --format '{{.Repository}} {{.ID}}' | grep "^$COMPOSE_PROJECT_NAME-" | sort; } >"$EV/images.txt"
fresh() { NO_BUILD=1 "$T/stack.sh" fresh >"$WORK/stack.log" 2>&1 || { tail -20 "$WORK/stack.log"; return 1; }; }
scn() { fresh && "$PY" "$T/scenario.py" --evidence "$EV" "$@"; }
stage() {
  case "$1" in
    defects) scripts/test-modules.sh known-defects ;;
    functional|quality|security) fresh && "$PY" "$T/$1.py" "$WORK/fx" "$EV" ;;
    resilience-extended) fresh && "$PY" "$T/resilience.py" "$WORK/fx" "$EV" ;;
    scenarios) scn all ;;
    scenario:*) scn "${1#scenario:}" ;;
    resilience) scn resilience ;;
    parallel) scn multi-importer ;;
    perf-diagnostic) fresh && "$PY" "$T/perf_pcap.py" "$EV" --name performance-diagnostic --importers 3 ;;
    performance) fresh && "$PY" "$T/perf_pcap.py" "$EV" --name performance-formal --importers 4 --duration 300 --drain-timeout 1200 ;;
    capacity) fresh && mkdir -p "$WORK/capacity" && "$PY" "$T/importer_capacity.py" "$WORK/capacity" "$EV" ;;
    *) echo "unknown stage: $1"; return 2 ;;
  esac
}
for s in "$@"; do
  echo "=== $s"; t0=$SECONDS
  stage "$s" 2>&1 | tee "$EV/${s//:/-}.log"
  [[ "${PIPESTATUS[0]}" == 0 ]] && rc=passed || { rc=failed; FAILED+=("$s"); }
  echo "$s $rc $((SECONDS - t0)) s" | tee -a "$EV/durations.txt"
done
[[ ${#FAILED[@]} == 0 ]] && echo "ALL STAGES PASSED" || { echo "STAGES WITH FAILURES: ${FAILED[*]}"; exit 1; }
