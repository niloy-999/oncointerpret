# Feature matrix (spec milestones → status)

Status: **EXEC** executed & passing here · **PART** partly verified / adapter only · **WRIT** written, not executed here · **GAP** not implemented. See `VERIFICATION_STATUS.md` for how each was checked.

| Milestone | Requirement | Status | Notes |
|---|---|:--:|---|
| M0 | README, spec, `.gitignore`, `.env.example`, licence (MIT), Makefile | EXEC | files present; `make setup` generates secrets |
| M0 | Compose for PostgreSQL/Redis (+ full stack) | WRIT | |
| M0 | pinned toolchain, CI skeleton | PART | ranges only; workflows written |
| M1 | FastAPI structure, OpenAPI, Alembic, users/roles/projects/cases/samples/files/audit tables | WRIT | 26 tables modelled; imports/lint checked only |
| M1 | AuthN + RBAC | PART | primitives EXEC; wiring WRIT |
| M1 | create/read/**update** project, case, sample | WRIT | PATCH endpoints included |
| M1 | dashboard shell & navigation | EXEC | rendered |
| M2 | upload endpoint + wizard, storage abstraction, SHA-256, status/error reporting, audit events | WRIT / EXEC (UI render, storage logic) | S3 storage is planned |
| M2 | header/sample/reference validation | EXEC | |
| M2 | unauthorized user cannot access file | WRIT | project-scoped 404 (tested in `test_api.py`, unexecuted) |
| M3 | normalization, original records + filter reasons preserved, stable keys, build mismatch blocked | EXEC | |
| M3 | bcftools wrapper | PART | fake-binary plumbing only |
| M3 | cyvcf2/pysam parsing | GAP (replaced) | built-in parser, see deviations |
| M4 | VEP adapter, version capture | PART | parser fixture only |
| M4 | annotations reproducible, missing fields handled, version in provenance | EXEC | offline annotator |
| M4 | persistence + variant detail API/UI | WRIT / EXEC (UI) | |
| M5 | provider interface, ClinVar, gnomAD, CIViC, provenance, unavailable-source handling | EXEC | synthetic format fixtures |
| M5 | COSMIC / OncoKB | PART | `LICENSE_REQUIRED` placeholders, no records |
| M5 | evidence browser UI | EXEC (render) | |
| M6 | configurable QC filters, versioned rules with explanations, insufficient-evidence state | EXEC | |
| M6 | AMP/ASCO/CAP-informed tier **hints**; ACMG-informed germline *evidence display* | PART | hints only; no automatic ACMG classification by design |
| M6 | reviewer workflow with mandatory rationale; audit trail | WRIT / EXEC (UI render) | |
| M7 | TMB with territory/policy, NOT_COMPUTABLE, limitations | EXEC | |
| M7 | MSI import interface (never inferred) | EXEC (core) / WRIT (endpoint) | no MSI *tool* integration (needs chosen method + data) |
| M7 | HRD | GAP | placeholder `NOT_AVAILABLE` |
| M7 | biomarker panel | EXEC (render) | |
| M8 | cohort context (cBioPortal format) | EXEC (synthetic) | real study untested |
| M8 | CNV / fusion import adapters; unsupported types fail safely | PART | tested; not wired into DB/UI |
| M8 | SV import | GAP | rejected explicitly |
| M9 | overview, case workspace, explorer/detail, evidence browser, biomarkers, review workspace, reports, empty/loading/error, responsive | EXEC (render) / WRIT (live data) | |
| M9 | report with provenance + disclaimer; PDF/JSON/CSV | EXEC | HTML/TSV also |
| M9 | UI permissions mirror API | PART | forms/nav gated by permission; server is authoritative |
| M10 | unit tests | EXEC | 100 core + 15 API-pure + 14 web |
| M10 | integration & E2E tests | WRIT | |
| M10 | benchmark/validation report on public truth data | GAP | plan in `validation-plan.md` |
| M10 | security review, dependency scanning | PART | self-review in `security-and-privacy.md`; CI scans written |
| M10 | Docker production profile, deployment guide | WRIT | |
| M10 | architecture diagrams, data dictionary (generated), dataset manifest, screenshots, README | EXEC | |
| M10 | backup/restore tested, CI green demonstrated | GAP | |
| — | Demo without paid credentials (synthetic fixtures clearly labelled) | EXEC | CLI + static UI |
