#!/usr/bin/env bash
# Isolated test stack: stack.sh build | fresh | up | down
#   fresh  removes the isolated project INCLUDING its volumes, then builds and starts it empty (NO_BUILD=1: no build)
# Works only on projects named netguard-systest*, never on the normal stack.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
[[ "$COMPOSE_PROJECT_NAME" == netguard-systest* ]] || { echo "refusing: project $COMPOSE_PROJECT_NAME"; exit 2; }
cd "$NETGUARD_ROOT"
[[ -f .env ]] || { echo "missing .env (cp .env.example .env and set the passwords)"; exit 2; }
case "${1:-up}" in
  build) docker compose --profile importer build --quiet ;;
  fresh) docker compose --profile importer down -v --remove-orphans
         [[ -n "${NO_BUILD:-}" ]] || docker compose --profile importer build --quiet
         docker compose up -d --wait ;;
  up)    docker compose up -d --build --wait ;;
  down)  docker compose --profile importer down -v --remove-orphans ;;
  *)     echo "usage: stack.sh build|fresh|up|down"; exit 2 ;;
esac
