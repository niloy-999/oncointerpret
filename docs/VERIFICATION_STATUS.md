# Verification status (December 2026)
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

