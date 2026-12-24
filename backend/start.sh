#!/usr/bin/env sh
set -eu

PORT="${PORT:-7860}"

echo "[start.sh] Starting Sabzi Wala background worker..."
python -m app.worker &
WORKER_PID=$!

cleanup() {
    echo "[start.sh] Shutting down API and worker..."
    kill "$WORKER_PID" 2>/dev/null || true
    if [ -n "${API_PID:-}" ]; then
        kill "$API_PID" 2>/dev/null || true
    fi
}
trap cleanup INT TERM

echo "[start.sh] Starting Sabzi Wala FastAPI on 0.0.0.0:${PORT} (1 worker)..."
python -m uvicorn app.main:app \
    --host 0.0.0.0 \
    --port "$PORT" \
    --workers 1 \
    --proxy-headers \
    --forwarded-allow-ips='*' &
API_PID=$!

# Exit if the API server exits so the container platform restarts cleanly
API_EXIT=0
wait "$API_PID" || API_EXIT=$?
cleanup
wait "$WORKER_PID" 2>/dev/null || true
exit "$API_EXIT"
