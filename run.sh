#!/bin/sh
# Build the web app and start StudyFlow at http://localhost:8000 (macOS, Linux).
# Needs uv (https://docs.astral.sh/uv/) and Node.js 22 or newer. Stop it with Ctrl+C.
set -eu
cd "$(dirname "$0")"
(cd frontend && npm ci --no-audit --no-fund && npm run build)
STUDYFLOW_STATIC_DIR="$(pwd)/frontend/dist"
export STUDYFLOW_STATIC_DIR
cd backend
exec uv run uvicorn --factory studyflow.main:create_app --host 127.0.0.1 --port 8000
