#!/usr/bin/env bash
# Module and contract test suites, identical locally and in CI.
#   scripts/test-modules.sh                  all suites
#   scripts/test-modules.sh importer ...     importer | analysis | contracts | kafka | backend | frontend
# analysis also accepts one test module: analysis:AlertTests
# known-defects reproduces issue #9 (state shared by independent datasets). It is no regular suite: it fails as long as
# the defect exists. (The #10 reproductions now pass and run as analysis:ProfileRegressionTests.)
# Results (console logs, JUnit where available) go to ${RESULTS_DIR:-test-results}. The exit code is 1 if any
# suite failed; nothing is skipped or retried. Needs Python 3.12+, Node 22+ and, for kafka/backend, Docker.
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"; cd "$ROOT"
OUT="$(mkdir -p "${RESULTS_DIR:-test-results}" && cd "${RESULTS_DIR:-test-results}" && pwd)"
VENV="${VENV:-$ROOT/.venv}"
export PYTHONDONTWRITEBYTECODE=1
python_env() {
  [[ -x "$VENV/bin/python" ]] || python3 -m venv "$VENV" || exit 2
  "$VENV/bin/python" -m pip install -q -r scripts/system-test/requirements.txt || exit 2
}
[[ $# -gt 0 ]] || set -- importer analysis contracts kafka backend frontend
[[ " $* " =~ \ (importer|analysis|contracts|kafka|known-defects) ]] && python_env
PY="$VENV/bin/python"; FAILED=()
source scripts/system-test/env.sh   # kafka and backend use the isolated Compose project
suite() {
  case "$1" in
    importer)  (cd modules/pcap-importer && "$PY" -m pytest -p no:cacheprovider --junitxml="$OUT/importer.xml" tests) ;;
    analysis)  (cd modules/analysis/Tests && rc=0 && for t in *Tests.py; do echo "== ${t%.py}"; "$PY" -m unittest -v "${t%.py}" || rc=1; done; exit $rc) ;;
    analysis:*) (cd modules/analysis/Tests && "$PY" -m unittest -v "${1#analysis:}") ;;
    known-defects) (cd modules/analysis/Tests/known_defects && rc=0 && for t in *Tests.py; do echo "== ${t%.py}"; "$PY" -m unittest -v "${t%.py}" || rc=1; done; exit $rc) ;;
    contracts) "$PY" contracts/kafka/validate.py && "$PY" -m pytest -p no:cacheprovider --junitxml="$OUT/contracts.xml" tests/test_kafka_example_contracts.py ;;
    kafka)     docker compose up -d --wait kafka && docker compose up --exit-code-from kafka-init kafka-init \
                 && "$PY" -m pytest -p no:cacheprovider --junitxml="$OUT/kafka.xml" tests/test_kafka_integration.py ;;
    backend)   docker compose up -d --wait postgres && docker compose build -q backend \
                 && docker compose run --rm --no-deps -T backend python manage.py makemigrations --check --dry-run \
                 && docker compose run --rm --no-deps -T backend pytest ;;
    frontend)  (cd frontend && npm ci --no-audit --no-fund && npm run lint && npm test && npm run build) ;;
    *) echo "unknown suite: $1"; return 2 ;;
  esac
}
for s in "$@"; do
  echo "=== $s"
  suite "$s" 2>&1 | tee "$OUT/${s//:/-}.log"
  [[ "${PIPESTATUS[0]}" == 0 ]] && echo "--- $s: passed" || { echo "--- $s: FAILED"; FAILED+=("$s"); }
done
[[ ${#FAILED[@]} == 0 ]] && echo "ALL SUITES PASSED" || { echo "FAILED SUITES: ${FAILED[*]}"; exit 1; }
