#!/usr/bin/env bash
# Render the site locally and build the transcortex.dev image.
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -d .venv ]; then
  python3 -m venv .venv
fi
.venv/bin/python -m pip install --requirement requirements.txt
.venv/bin/python build.py
docker build -t transcortex.dev:latest .

echo
echo "Image built: transcortex.dev:latest"
echo "Run: docker run -d --name transcortex -p 8080:8080 transcortex.dev:latest"