# Verification status — read this first

This project was built in an **offline sandbox** (Python 3.12 stdlib + Jinja2/ReportLab/PyYAML, Node 22, esbuild, `tsc`, headless Chromium). It had **no network, no Docker, no PostgreSQL/Redis, no FastAPI/SQLAlchemy/Next.js installed, no bcftools, no VEP.** Therefore parts of the system **could not be executed by the authors**. This document says exactly which, so you can decide what to trust.

## Legend
**EXECUTED** = run here, passing · **PARTIAL** = static/stand-in checks only · **WRITTEN** = authored to spec, never executed

| # | Component | Status | Evidence / how it was checked |
|---|---|---|---|
| 1 | Scientific core `pipeline/` (VCF validation, build checks, normalization, offline annotator, evidence adapters, cohort, TMB/MSI gates, prioritization, reports, resumable runner, CLI, CNV/fusion importers) | **EXECUTED** | `python -m unittest discover -s pipeline/tests -t .` → **100 tests OK** (warnings-as-errors for ResourceWarning). Includes an independent brute-force normalization oracle with a mutation check, 24 design-derived annotation truths, resume/idempotency/failure-injection, determinism and sample-report generation |
| 2 | Synthetic dataset generator | **EXECUTED** | byte-for-byte reproducible (tested; found and fixed a gzip-mtime nondeterminism); checksums in `datasets/synthetic/manifest.yaml` |
| 3 | PDF/HTML/CSV/JSON reports | **EXECUTED** | generated in tests; PDF rendered to an image and inspected; samples in `docs/sample-report/` |
| 4 | API security primitives (scrypt, JWT, RBAC matrix, rate limiter, dashboard metrics math) | **EXECUTED** | `apps/api/tests/test_pure_core.py` → **15 tests OK** (incl. `alg=none`, forged payload, expiry) |
| 5 | File storage safety (traversal, size cap, no partial files) | **EXECUTED** (isolated) | ad-hoc check of `LocalStorage` logic |
| 6 | Web pure logic (formatters, chart geometry, API client helpers) | **EXECUTED** | `tsx --test` → **14 tests OK** |
| 7 | Web UI rendering (all 16 routes) | **EXECUTED** in headless Chromium | components bundled with esbuild (shimmed `next/link`/`next/navigation`) and rendered from real pipeline output in **static demo mode**: 0 console errors/warnings, 0 horizontal overflow at 1440 px and 390 px; screenshots in `docs/screenshots/` |
| 8 | Web type-check | **PARTIAL** | `tsc --noEmit` exit 0, but with **stubbed React/Next typings** (real `@types/react` was unavailable). It caught one real typing bug (fixed). Run `npm run typecheck` for the authoritative result |
| 9 | Next.js build/routing glue (`app/layout.tsx`, `next.config.mjs`, standalone Docker build) | **WRITTEN** | `next build` was never run |
| 10 | FastAPI app, routers, SQLAlchemy models, services, seed, datasets CLI | **PARTIAL** | all 33 modules parse; symbol-table lint finds 0 undefined names (lint verified against a planted bug); every module imports cleanly under stand-in libraries (catches import/cycle errors only). **No request has ever been served and no SQL has ever run** |
| 11 | Alembic baseline + PostgreSQL audit trigger | **WRITTEN** | never run against a database |
| 12 | API integration tests (`apps/api/tests/test_api.py`: auth, lockout, RBAC, project isolation, upload→validate→run→review→report, contract parity) | **WRITTEN** | parse + lint only; **never executed** |
| 13 | RQ worker, Redis queue | **WRITTEN** | |
| 14 | Docker Compose, Dockerfiles | **WRITTEN** | YAML parses; nothing built or started |
| 15 | GitHub Actions (ci, security) | **WRITTEN** | YAML parses; never run. Action versions (`checkout@v4`, `setup-python@v5`, `setup-node@v4`, `gitleaks-action@v2`, `trivy-action@0.28.0`) should be re-checked |
| 16 | Playwright E2E spec | **WRITTEN** | needs a running stack |
| 17 | bcftools wrapper | **PARTIAL** | command construction and the concordance/discordance gate tested with a **fake** executable; real `bcftools norm` never run (`scripts/bcftools_parity.py` does it in CI) |
| 18 | VEP adapter | **PARTIAL** | CSQ parser tested on a **hand-written format fixture (not real VEP output)**; VEP never executed |
| 19 | CIViC adapter on real CIViC dumps | **PARTIAL** | works on the documented interchange TSVs; mapping from real nightly dumps unverified |
| 20 | Dependency lockfiles | **NOT GENERATED** | impossible offline; `requirements*.txt` use compatible ranges; run `make lock-api` and `npm install`, then commit the locks |
| 21 | Backup/restore drill, load/performance tests, accessibility audit | **NOT DONE** | |

## First things to run on your machine
```bash
# should pass immediately (stdlib + jinja2/reportlab/pyyaml)
make doctor && make test-core
# UI in your browser, no backend (npm install first run)
make static-demo
# first execution of the API layer: expect to fix small things
pip install -r apps/api/requirements-dev.txt && make test-api
# full stack; then: make e2e
make up
# prints PASS/FAIL/SKIP for everything runnable locally
make verify
```
If something in the *WRITTEN/PARTIAL* rows fails, that is expected-risk, not a surprise: send the failing output and it can be fixed quickly.
