# OncoInterpret

**Research-use cancer variant interpretation workspace.** Upload a VCF, validate it against a reference build, normalize and annotate variants, aggregate evidence from public sources with full provenance, compute TMB only when it is scientifically computable, prioritize *candidates for review*, record human review with a mandatory rationale, and export reports.

> **Research use only. Not a medical device. Not for clinical decision-making.** Automated output is *candidate prioritization*, never a diagnosis or treatment recommendation.

![OncoInterpret dashboard](docs/screenshots/01-dashboard-dark.png)

## Verification status (December 2026)
| Check | Result |
|---|---|
| App running locally (web + API, macOS) | Working |
| Core tests (100) and lint | Passing |
| API tests (45) on SQLite and PostgreSQL, migrations | Passing in CI |
| Web type check, unit tests, production build | Passing in CI |
| Normalization cross-check against bcftools | Passing in CI |
| Docker Compose + Playwright end-to-end | Passing in CI |
| Real-data run: public TCGA melanoma cases on GRCh38 with Ensembl and ClinVar (local, `scripts/real_case.py`) | Completed; variants and read counts cross-checked against the source MAF |
| VEP annotation with real data | Not yet run |

All bundled data is **synthetic and fictional**. The software has not been scientifically or clinically validated.

## Quick start (pick one)

**1. Scientific core only (no services; seconds).** Needs Python ≥ 3.11 and `pip install jinja2 reportlab pyyaml`.
```bash
# checks your environment
make doctor
# 100 tests
make test-core
# runs the synthetic end-to-end demo -> demo_output/ (JSON, CSV, HTML, PDF reports)
make demo
```
**2. Web UI preview (read-only, no backend).** Needs Node ≥ 20.
```bash
# http://localhost:3000 — real pipeline results from the synthetic dataset
make static-demo
```
**3. Full stack (PostgreSQL + Redis + API + worker + web).** Needs Docker.
```bash
# creates .env with random secrets, builds, migrates, seeds the synthetic demo
make up
# Web http://localhost:3000   API http://localhost:8000/docs (dev only)
# Logins (passwords are in .env): admin@example.org (ONCO_ADMIN_PASSWORD); analyst@/reviewer@/viewer@example.org (ONCO_DEMO_PASSWORD)
# Playwright against the running stack
make e2e
```
`make verify` prints a PASS / FAIL / SKIP table for everything runnable on your machine. Run `make lock-api` and `cd apps/web && npm install` once, and commit the generated lockfiles.

## What it does
| Stage | Behaviour (details: [docs/pipeline-methods.md](docs/pipeline-methods.md)) |
|---|---|
| Validate | content-sniffed VCF checks; **GRCh37/GRCh38/other build mismatches are blocked**; REF alleles checked against the reference; multi-sample columns must be mapped explicitly |
| Normalize | trim + left-align (Tan et al.), multiallelic split, stable keys; independent oracle + optional bcftools cross-check |
| Annotate | pinned VEP adapter, or built-in offline gene-model annotator (reference implementation) |
| Evidence | ClinVar / gnomAD / CIViC-format snapshots with source, record id, release, retrieval time; COSMIC/OncoKB shown as `LICENSE_REQUIRED` (never imitated); stale/assembly-mismatch states |
| Biomarkers | TMB = counted ÷ declared callable Mb with explicit germline policy, else `NOT_COMPUTABLE` + reason; MSI import-only; HRD n/a |
| Prioritize | versioned transparent rules; every fired rule listed; tier **hints** (not assignments); filtered variants kept with reasons |
| Review | append-only decisions + notes, rationale required, full audit trail |
| Report | JSON / CSV / TSV / HTML / PDF with provenance, source versions, biomarker states, limitations, research-use notice |

## Repository map
```
pipeline/            scientific core (framework-free, tested) + CLI:  python -m pipeline demo|run|validate
apps/api/            FastAPI service, SQLAlchemy models, Alembic, RQ jobs, tests
apps/web/            Next.js UI (plain CSS design system, SVG charts), unit tests, Playwright E2E, static demo data
datasets/synthetic/  deterministic fictional dataset (+ manifest, design-derived expected truths)
docs/                architecture, methods, API, DB (generated dictionary + ER), security, validation plan, UX mapping, status
scripts/             synthetic generator, static-demo exporter, doctor/verify, bcftools parity, public-data fetch (opt-in)
reports/templates/   HTML report template
```

## Known limitations (honest list)
* Small variants only; **no CNV/SV/fusion detection** (importers exist but are not wired into the UI/DB); no HRD; MSI only by import.
* The offline annotator is a reference implementation (see its scope in the methods doc); use pinned VEP for real data.
* Rule thresholds, QC defaults and tier hints are **transparent heuristics, not validated** clinical cut-offs. The validation plan lists what must be done before any scientific claim.
* Pure-Python snapshot indexes load into memory (restrict ClinVar/gnomAD to your regions); VCF parsing is not optimized for very large files.
* Security is baseline research-grade (see [docs/security-and-privacy.md](docs/security-and-privacy.md)): no TLS termination, SSO/MFA, encryption at rest or malware scanning.

## Next steps
Complete the [validation plan](docs/validation-plan.md) with a pinned VEP and a benchmark VCF.

## Demo panel dataset (real gene names)
`datasets/demo_panel/` is a generated compact genome (`ONCO-DEMO-PANEL-1`) with TP53, KRAS, NRAS, BRAF, EGFR, PIK3CA, PTEN and IDH1, five realistic cases (lung adenocarcinoma tumor-normal pair and relapse, colorectal, melanoma, glioma) and ClinVar-, gnomAD- and CIViC-format records. Gene symbols, strands and hotspot protein changes are real; sequences, coordinates and evidence records are generated or illustrative, not GRCh38 and not official releases. See [datasets/demo_panel/README.md](datasets/demo_panel/README.md).

## Real-data test case
`python scripts/real_case.py fetch|prepare|run` analyses one public TCGA tumor/normal case on the real GRCh38 reference (about 1 GB of downloads). `bash scripts/real_local.sh` then runs that case in the web application on your machine. See [docs/real-case.md](docs/real-case.md).

## Accounts and administration
Visitors request access at `/signup`; an administrator approves them in the **Admin** panel and each approved user gets a private workspace. See [docs/admin-and-signup.md](docs/admin-and-signup.md).

## Documentation index
[VERIFICATION_STATUS](docs/VERIFICATION_STATUS.md) · [Walkthrough](docs/walkthrough.md) · [Architecture](docs/architecture.md) · [Methods](docs/pipeline-methods.md) · [API](docs/api-contracts.md) · [Database](docs/database-design.md) ([dictionary](docs/data-dictionary.md), [ER](docs/er-diagram.md)) · [Security & privacy](docs/security-and-privacy.md) · [Validation plan](docs/validation-plan.md) · [Dashboard UX](docs/dashboard-ux.md) · [Data licensing](docs/data-sources-and-licensing.md) · [Real-data mode](docs/real-data-mode.md) · [Feature matrix](docs/feature-matrix.md) · [Deviations](docs/DEVIATIONS.md) · [Sample report](docs/sample-report/) · original [PROJECT_SPEC](PROJECT_SPEC.md)

## Licence
MIT for the code (see `LICENSE`). Third-party data is governed by its own terms.

## Troubleshooting
* **macOS zsh: `make: *** No rule to make target '#'`** — you pasted a command line with a trailing `# comment`. zsh does not treat `#` as a comment interactively. Paste commands without comments, or run `setopt interactivecomments` once.
* **`make test-core` fails on a different platform than where the dataset was generated** — please report it; the synthetic dataset is designed to be byte-identical everywhere (a zlib-dependent fixture was fixed for exactly this reason).
