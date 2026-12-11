# API contracts

Base path `/api/v1`. JSON everywhere. Interactive OpenAPI at `/docs` (only when `ONCO_ENVIRONMENT=dev`). Authentication: `Authorization: Bearer <JWT>` from `POST /auth/login`.
TypeScript mirror of every response shape: [`apps/web/lib/types.ts`](../apps/web/lib/types.ts). **Contract parity** between the live API and the demo JSON the UI was verified against is enforced by `apps/api/tests/test_api.py` (`test_*_contract`).

## Conventions
* **Errors:** `{"error": {"code": "NOT_FOUND", "message": "…", "request_id": "…", "details"?: …}}`; `X-Request-ID` header on every response. Codes are stable (`UNAUTHENTICATED`, `INVALID_TOKEN`, `INVALID_CREDENTIALS`, `RATE_LIMITED`, `FORBIDDEN`, `NOT_FOUND`, `CONFLICT`, `VALIDATION_ERROR`, `FILE_TOO_LARGE`, `NOT_A_VCF`, `FILE_INVALID`, `BUILD_MISMATCH`, `NO_REFERENCE`, `NOT_RETRYABLE`, `NOT_COMPLETED`, …). 5xx never exposes internals.
* **Pagination:** `?page=1&page_size=25` (max 200) → `{items, total, page, page_size}`. Sorting: `sort`, `order=asc|desc` (whitelisted fields).
* **Scoping:** objects outside the caller's projects return **404**.
* **Status vocab:** run `QUEUED|RUNNING|COMPLETED|FAILED`; stage `PENDING|RUNNING|SUCCEEDED|FAILED|SKIPPED`; biomarker `AVAILABLE|NOT_COMPUTED|NOT_COMPUTABLE|NOT_AVAILABLE|FAILED`; source `AVAILABLE|STALE|UNAVAILABLE|LICENSE_REQUIRED|ASSEMBLY_MISMATCH|ERROR`.

## Endpoints

| Method & path | Permission | Notes |
|---|---|---|
| `POST /auth/login` | public (rate-limited) | generic failure message; lockout after 5 failures |
| `GET /auth/me` | any | roles + permissions |
| `GET /system/info`, `GET /health` | public | org name, notice, db/queue status |
| `GET /dashboard/summary?days=30` | `analysis:read` | every figure computed from stored data in the caller's scope |
| `GET /search?q=` | `variant:read` | genes, variants, cases (LIKE wildcards escaped) |
| `GET/POST /projects` | `project:read` / `project:write` (admin) | |
| `GET/POST /cases`, `GET /cases/{id}`, `POST /cases/{id}/samples` | `case:read` / `case:write` | `409` on duplicate codes |
| `POST /samples/{id}/files` (multipart `file`) | `file:upload` | streamed, size-capped, SHA-256; content sniffed (`NOT_A_VCF`); client file name is display-only |
| `POST /files/{id}/validate` | `analysis:run` | validates against the registered reference; stores the report |
| `GET /analyses`, `GET /analyses/{id}` | `analysis:read` | detail includes stages, validation issues, sources, provenance |
| `POST /samples/{id}/analyses` | `analysis:run` | idempotent; blocks invalid file / build mismatch / missing reference |
| `POST /analyses/{id}/retry` | `analysis:run` | FAILED only; resumes from the failed stage |
| `POST /analyses/{id}/msi-import` | `biomarker:import` | creates a **new** run recording an imported MSI result |
| `GET /analyses/{id}/variants`, `GET /variants`, `GET /variants/{id}` | `variant:read` | filters: `q, analysis_id, candidate_level, consequence, review_status, filter_status` |
| `GET /analyses/{id}/biomarkers`, `GET /analyses/{id}/gene-drug` | `analysis:read` / `evidence:read` | gene–drug = *research information, not recommendations* |
| `POST /variants/{id}/reviews` | `review:write` | `rationale` ≥ 10 chars required; append-only |
| `POST /variants/{id}/notes` | `note:write` | append-only; separate from decisions |
| `GET /evidence`, `GET /evidence/sources` | `evidence:read` | |
| `POST /analyses/{id}/reports`, `GET /reports` | `report:generate` / `report:read` | |
| `GET /reports/{id}/download` | `report:read` (+ `export:download` for json/csv/tsv) | audited |
| `GET /reports/{id}/preview` | `report:read` | HTML with a locked-down CSP |
| `GET /pipeline-profiles`, `GET /reference-datasets` | `analysis:read` | server-side paths never returned |
| `GET/POST/PATCH /admin/users`, `GET /admin/jobs`, `GET /admin/audit` | admin | |

## Role matrix

| Capability | admin | analyst | reviewer | viewer |
|---|:--:|:--:|:--:|:--:|
| Read projects/cases/runs/variants/evidence/reports | ✓ | ✓ | ✓ | ✓ |
| Create cases/samples, upload, run, retry, import MSI | ✓ | ✓ | – | – |
| Generate reports, raw exports (json/csv/tsv) | ✓ | ✓ | ✓ | – (PDF/HTML download only) |
| Add notes | ✓ | ✓ | ✓ | – |
| Review decisions | ✓ | – | ✓ | – |
| Users, jobs, audit, projects | ✓ | – | – | – |

Non-admins see only projects they are a member of.
