#!/usr/bin/env bash
set -euo pipefail
api_port="${API_PORT:-8000}"
frontend_port="${FRONTEND_PORT:-3000}"
deadline=$((SECONDS + ${READY_TIMEOUT:-600}))
until curl -fsS "http://127.0.0.1:${api_port}/health/ready" >/dev/null 2>&1; do
  if [ "$SECONDS" -ge "$deadline" ]; then
    echo "API did not become ready; current readiness:"
    curl -sS "http://127.0.0.1:${api_port}/health/ready" || true
    exit 1
  fi
  sleep 3
done
echo "API ready at http://127.0.0.1:${api_port}"
until curl -fsS "http://127.0.0.1:${frontend_port}" >/dev/null 2>&1; do
  if [ "$SECONDS" -ge "$deadline" ]; then
    echo "Frontend did not respond"
    exit 1
  fi
  sleep 3
done
echo "Frontend ready at http://127.0.0.1:${frontend_port}"
