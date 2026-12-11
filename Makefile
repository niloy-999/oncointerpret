.PHONY: help setup up down logs ps test test-core test-api test-web typecheck lint demo synthetic demo-data static-demo e2e lock-api doctor verify clean
PY ?= python3
help:  ## list targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-14s %s\n", $$1, $$2}'

setup:  ## create .env with random secrets (never overwrites)
	$(PY) scripts/make_env.py
up: setup  ## build and start the full stack (db, redis, api, worker, web)
	docker compose up --build -d
	@echo "Web: http://localhost:3000   API docs (dev only): http://localhost:8000/docs   (logins: see .env)"
down:  ## stop the stack (keeps volumes)
	docker compose down
logs:  ## follow logs
	docker compose logs -f --tail=100
ps:  ## service status
	docker compose ps

demo:  ## run the synthetic end-to-end demo with the CLI (no services needed; stdlib + jinja2 + reportlab + pyyaml)
	$(PY) -m pipeline demo --out demo_output
synthetic:  ## regenerate the deterministic synthetic dataset
	$(PY) scripts/make_synthetic_data.py
demo-data:  ## regenerate static demo JSON for the web UI from real pipeline runs
	$(PY) scripts/export_static_demo.py
static-demo:  ## run the web UI read-only from static demo data (no backend)
	cd apps/web && npm install && NEXT_PUBLIC_DEMO_MODE=static npm run dev

test: test-core test-api test-web  ## all tests
test-core:  ## scientific core tests (stdlib + jinja2 + reportlab + pyyaml)
	$(PY) -m unittest discover -s pipeline/tests -t .
test-api:  ## API tests (needs: pip install -r apps/api/requirements-dev.txt)
	cd apps/api && $(PY) -m pytest -q
test-web:  ## web unit tests (needs: cd apps/web && npm install)
	cd apps/web && npm test
typecheck:  ## TypeScript type check
	cd apps/web && npm run typecheck
lint:  ## ruff (needs: pip install ruff)
	ruff check pipeline apps/api scripts
e2e:  ## Playwright end-to-end tests against a running stack (make up first)
	cd apps/web && npx playwright install chromium && npm run e2e
lock-api:  ## generate a pinned requirements.lock for the API (needs pip-tools)
	cd apps/api && pip-compile --generate-hashes -o requirements.lock requirements.txt

doctor:  ## check your environment
	bash scripts/doctor.sh
verify:  ## run every check that works on this machine and print a status table
	bash scripts/verify.sh
clean:  ## remove generated local artefacts
	rm -rf demo_output apps/web/.next apps/web/node_modules .pytest_cache datasets/synthetic/reference/*.fai
