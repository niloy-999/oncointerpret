# Database design

PostgreSQL 16 in production; SQLite for local development and tests (portable types: `Uuid`, `JSON`→`JSONB`, CHECK-constrained string enums). SQLAlchemy 2.0 models in `apps/api/app/models.py`; **[data dictionary](data-dictionary.md)** and **[ER diagram](er-diagram.md)** are generated from them (`make` target: `python scripts/gen_data_dictionary.py`).

## Entity groups
* **Identity & access:** `users`, `roles`, `user_roles`, `projects`, `project_members`.
* **Clinical-research context:** `cases` (pseudonymous `case_code`, never direct identifiers), `samples`, `sample_relationships`, `files` (server-generated `storage_key`, SHA-256, validation report).
* **Execution & provenance:** `analysis_runs` (config snapshot + hash, input hash, versions, idempotency key), `pipeline_stages` (tool, version, parameters, fingerprints, durations, errors), `pipeline_profiles`, `reference_datasets` (paths are server-side only).
* **Variants:** `variants` (normalized identity shared across runs) → `sample_variants` (per-run observation: metrics, filter reasons, original record, automated assessment, denormalized read model) → `variant_annotations`, `variant_evidence`.
* **Evidence & knowledge:** `evidence_sources` (release/retrieval/assembly snapshots), `gene_drug_evidence`, `cohort_studies`, `cohort_observations`.
* **Interpretation & output:** `biomarker_results`, `review_decisions` (append-only history), `review_notes` (append-only), `reports`.
* **Accountability:** `audit_events` (append-only; PostgreSQL trigger rejects `UPDATE`/`DELETE`).

## Decisions
* **Run-scoped annotations/evidence** hang off `sample_variants`, so a variant's annotation version and evidence release are exactly those used by that run (a re-run with newer snapshots produces new rows rather than mutating history).
* **Denormalized read model** on `sample_variants` (gene, HGVS, consequence, ClinVar, AF, evidence count) keeps list/filter queries index-friendly; the canonical detail remains in child tables.
* **Reviews are protected:** persisting a run is refused when decisions exist for it (`runs are immutable after review`).
* **No genomic content in audit logs**, no filenames, no free text (lengths/ids/status transitions only).
* **Indexes:** variant key (unique), locus, run→variants, candidate level, gene, review status, run status/created, audit action.

## Migration policy
`0001_baseline` materialises the models with `metadata.create_all` (guaranteeing it matches them at the first release) and adds the audit trigger on PostgreSQL. CI runs `alembic upgrade head → downgrade base → upgrade head → alembic check` against PostgreSQL to detect drift. **After the first real deployment:** stop editing models without a new explicit revision (`alembic revision --autogenerate`), and replace the baseline body with frozen explicit DDL.

## Backup / restore
`pg_dump -Fc` for the database **plus** the `appdata` volume (uploads, run checkpoints, reports); restore with `pg_restore` into an empty database and `alembic upgrade head`. *Documented but not exercised in the build environment (no PostgreSQL available): run the restore drill before relying on it.*

## Retention (to decide per deployment)
Uploads and run checkpoints can contain genomic data: define retention, encryption at rest (volume/disk level) and deletion procedures with your data-protection officer (see `docs/security-and-privacy.md`).
