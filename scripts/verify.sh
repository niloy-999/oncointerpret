#!/usr/bin/env bash
# Runs every check available on THIS machine and prints an honest status table (PASS / FAIL / SKIP with reason).
cd "$(dirname "$0")/.." || exit 1
declare -a ROWS; FAIL=0
run() { local name="$1"; shift; if out=$("$@" 2>&1); then ROWS+=("PASS|$name"); else ROWS+=("FAIL|$name"); FAIL=1; echo "----- $name failed -----"; echo "$out" | tail -25; fi; }
skip() { ROWS+=("SKIP|$1  ($2)"); }
run "core unit tests (pipeline: validation, normalization, annotation, evidence, TMB/MSI, prioritization, reports, resume)" python3 -m unittest discover -s pipeline/tests -t .
run "API pure-module tests (password hashing, JWT, RBAC, rate limit, metrics)" bash -c 'cd apps/api && PYTHONPATH=. python3 -m unittest tests.test_pure_core'
if python3 -c "import fastapi, sqlalchemy, httpx, pytest" 2>/dev/null; then run "API integration tests (pytest, SQLite)" bash -c 'cd apps/api && python3 -m pytest -q'; else skip "API integration tests" "pip install -r apps/api/requirements-dev.txt"; fi
if [ -d apps/web/node_modules ]; then run "web typecheck" bash -c 'cd apps/web && npm run -s typecheck'; run "web unit tests" bash -c 'cd apps/web && npm test --silent'; else skip "web typecheck + unit tests" "cd apps/web && npm install"; fi
if command -v docker >/dev/null && [ -f .env ]; then run "docker compose config" docker compose config -q; else skip "docker compose config" "needs docker and .env (make setup)"; fi
if command -v bcftools >/dev/null; then run "bcftools normalization cross-check" python3 scripts/bcftools_parity.py; else skip "bcftools normalization cross-check" "bcftools not installed"; fi
echo; echo "================ verify summary ================"
for r in "${ROWS[@]}"; do printf "  %-5s %s\n" "${r%%|*}" "${r#*|}"; done
echo "================================================"
exit $FAIL
