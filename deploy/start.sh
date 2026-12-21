#!/bin/sh
# Runs the FastAPI backend (internal only) and the Next.js server (on the platform's $PORT).
# If either one exits, the other is stopped too, so the platform sees a failure and restarts.
set -eu

cd /app/api
uvicorn app.main:app --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips 127.0.0.1 &
api=$!

cd /app/web
HOSTNAME=0.0.0.0 node server.js &
web=$!

trap 'kill "$api" "$web" 2>/dev/null; wait; exit 0' TERM INT

while kill -0 "$api" 2>/dev/null && kill -0 "$web" 2>/dev/null; do
  sleep 2
done
echo "A CapitalLens process exited; stopping the container." >&2
kill "$api" "$web" 2>/dev/null || true
exit 1
