# Build the web app and start StudyFlow at http://localhost:8000 (Windows PowerShell).
# Needs uv (https://docs.astral.sh/uv/) and Node.js 22 or newer. Stop it with Ctrl+C.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Push-Location frontend
npm ci --no-audit --no-fund
npm run build
Pop-Location

$env:STUDYFLOW_STATIC_DIR = (Resolve-Path "frontend/dist").Path
Push-Location backend
try {
    uv run uvicorn --factory studyflow.main:create_app --host 127.0.0.1 --port 8000
} finally {
    Pop-Location
}
