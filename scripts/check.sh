#!/usr/bin/env bash
# Lint, test and build everything. Needs backend/.venv (scripts/dev_env.sh) and frontend/node_modules (npm ci).
set -euo pipefail
project_dir="$(cd "$(dirname "$0")/.." && pwd)"
cd "$project_dir/backend"
.venv/bin/ruff check --config pyproject.toml app tests ../scripts ../powerfactory
.venv/bin/python -m pytest -q
cd "$project_dir/frontend"
npm run check
npm audit --audit-level=moderate
