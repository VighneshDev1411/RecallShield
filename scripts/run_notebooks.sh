#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
set -a
[ -f .env ] && . ./.env
set +a
export DATA_DIR="$ROOT/data" ARTIFACT_DIR="$ROOT/artifacts" MODEL_CACHE_DIR="$ROOT/.models" HF_HOME="$ROOT/.models/hf"
export FASTEMBED_CACHE_PATH="$ROOT/.models/fastembed" PYTHONPATH="$ROOT/backend:$ROOT" TOKENIZERS_PARALLELISM=false
export DATABASE_URL="${DATABASE_URL:-postgresql+asyncpg://recallshield:recallshield@localhost:5433/recallshield}"
export QDRANT_URL="${QDRANT_URL:-http://localhost:6333}"
exec backend/.venv/bin/python scripts/run_notebooks.py "$@"
