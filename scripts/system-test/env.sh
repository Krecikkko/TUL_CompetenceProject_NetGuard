# Source this file (bash) to point `docker compose` at the isolated test stack:
#   source scripts/system-test/env.sh
# Every value can be overridden beforehand. Nothing here touches the normal stack.
NETGUARD_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-netguard-systest}"
[[ "$COMPOSE_PROJECT_NAME" == netguard-systest* ]] || { echo "refusing: COMPOSE_PROJECT_NAME=$COMPOSE_PROJECT_NAME is not an isolated test project" >&2; exit 2; }
export COMPOSE_FILE="$NETGUARD_ROOT/compose.yaml:$NETGUARD_ROOT/scripts/system-test/compose.isolated.yaml${SYSTEST_EXTRA_COMPOSE:+:$SYSTEST_EXTRA_COMPOSE}"
export KAFKA_HOST_PORT="${KAFKA_HOST_PORT_OVERRIDE:-29094}"
export BACKEND_HOST_PORT="${BACKEND_HOST_PORT:-28000}"
export FRONTEND_HOST_PORT="${FRONTEND_HOST_PORT:-23000}"
export API_URL="http://127.0.0.1:${FRONTEND_HOST_PORT}/api"
export FRONTEND_URL="http://127.0.0.1:${FRONTEND_HOST_PORT}"
export KAFKA_BOOTSTRAP_SERVERS="127.0.0.1:${KAFKA_HOST_PORT}"
# Monitored service of the isolated stack's analysis (Config.serviceIp). The labelled flow fixtures of fixtures.py and
# the load of performance.py use 127.1.1.1; PCAP scenarios (scenario.py) set their own address per capture.
export NETGUARD_SERVICE_IP="${NETGUARD_SERVICE_IP:-127.1.1.1}"
