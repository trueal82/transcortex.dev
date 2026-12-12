#!/usr/bin/env bash
# Local dev loop: rebuild site/ when sources change, serve it with
# Python's built-in HTTP server. Usage: ./dev.sh [port]  (default 1234)
set -euo pipefail
cd "$(dirname "$0")"

PORT="${1:-1234}"
INTERVAL=1
WATCH_DIRS="pages templates assets"

if [ ! -d .venv ]; then
  echo "Creating virtual environment in .venv"
  python3 -m venv .venv
fi
source .venv/bin/activate
python3 -m pip install --requirement requirements.txt

fingerprint() {
  {
    find $WATCH_DIRS -type f -exec shasum -a 256 {} +
    shasum -a 256 build.py requirements.txt
  } | sort | shasum -a 256
}

python3 build.py
python3 -m http.server "$PORT" --bind 127.0.0.1 --directory site &
SERVER_PID=$!
trap 'kill "$SERVER_PID" 2>/dev/null; exit' INT TERM

echo "Serving site/ at http://127.0.0.1:${PORT} (Ctrl+C to stop)"
echo "Watching ${WATCH_DIRS} and build.py for changes every ${INTERVAL}s"

open "http://127.0.0.1:${PORT}" 2>/dev/null || true

last=$(fingerprint)
while true; do
  sleep "$INTERVAL"
  current=$(fingerprint)
  if [ "$current" != "$last" ]; then
    echo "== change detected $(date +%H:%M:%S), rebuilding =="
    if python3 -m pip install --requirement requirements.txt; then
      python3 build.py || echo "build FAILED — serving last good build"
    else
      echo "dependency install FAILED — serving last good build"
    fi
    last=$current
  fi
done