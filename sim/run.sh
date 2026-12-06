#!/usr/bin/env bash
# Simulated restricted environment. See sim/README.md.
#   sim/run.sh            run the automated test suite
#   sim/run.sh shell      interactive shell in the client (proxy logs: sim/run.sh logs)
#   sim/run.sh logs       follow the proxy's ALLOW/BLOCK log
#   sim/run.sh down       tear everything down
set -euo pipefail
cd "$(dirname "$0")"
export HOST_UID=$(id -u) HOST_GID=$(id -g)
dc() { docker compose "$@"; }

case "${1:-test}" in
  test)
    rm -rf out && mkdir -p out
    dc build -q client
    dc up -d proxy
    rc=0
    dc run --rm -v "$PWD/client/run-tests.sh:/run-tests.sh:ro" client bash /run-tests.sh || rc=$?
    dc logs --no-log-prefix proxy | grep -E 'BLOCK|\] AGE ' >out/proxy-blocks.log || true
    echo "proxy blocks/age-filters: sim/out/proxy-blocks.log"
    dc down
    exit "$rc"
    ;;
  shell)
    dc build -q client
    dc up -d proxy
    dc run --rm client bash
    ;;
  logs) dc logs -f proxy ;;
  down) dc down -v ;;
  *) echo "usage: $0 [test|shell|logs|down]" >&2; exit 2 ;;
esac
