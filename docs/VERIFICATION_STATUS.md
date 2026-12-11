# Verification status (December 2026)
| Check | Result |
|---|---|
| App running locally (web + API + SQLite, macOS) | Working |
| API tests on SQLite (45) | Passing |
| Web type check, unit tests, production build | Passing in CI |
| Normalization cross-check against bcftools | Passing in CI |
| Lint (`ruff`) | Failing in CI |
| Docker Compose + Playwright end-to-end | Failing in CI (stack does not start) |
| PostgreSQL tests and migrations | Not yet run (CI stops at lint) |
| Security scans workflow | Failing in CI (cause not yet checked) |
| VEP annotation | Not yet run |

All bundled data is **synthetic and fictional**. The software has not been scientifically or clinically validated.

