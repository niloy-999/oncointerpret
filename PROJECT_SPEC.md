# OncoInterpret — Complete Project Blueprint
**Version:** 1.0  
**Project type:** Research/educational cancer-genomics interpretation platform  
**Primary implementation:** Python + FastAPI + PostgreSQL + Next.js  
**Purpose:** Build a reproducible, auditable, modular platform demonstrating cancer variant annotation, evidence aggregation, biomarker analysis, and clinically oriented reporting.

> **Important safety and scope statement:** OncoInterpret is a research/educational prototype. It is not a medical device, clinical decision-support product, or diagnostic service. It must never issue patient-care recommendations or claim that an automated result is a diagnosis. All interpretation outputs must show evidence, provenance, limitations, uncertainty, and a clear “research use only” notice. Clinical deployment would require qualified clinical governance, validation, regulatory review, security controls, and laboratory accreditation as applicable.

---

## 1. Executive summary

OncoInterpret accepts genomic variant data and associated sample metadata, processes variants through a reproducible annotation workflow, aggregates evidence from public cancer/genetics resources, calculates selected biomarkers when valid inputs and methods are available, and presents results in an interactive dashboard with exportable reports.

The platform should support:
- Tumor and germline sample workflows, clearly distinguished.
- SNVs and small indels in the initial release.
- Extensible data models for CNVs, structural variants, and gene fusions.
- Annotation with reference genome and transcript provenance.
- Evidence aggregation from ClinVar, gnomAD, CIViC, COSMIC (where licensed/available), and OncoKB (only where access terms permit).
- Explicitly versioned and configurable variant classification logic.
- TMB calculation only when the input supports a defensible denominator and filtering strategy.
- MSI results only when produced by an appropriate validated upstream tool and suitable data; do not infer MSI from an ordinary small VCF.
- Gene–drug evidence links with source, evidence level, disease context, and date/version.
- Cohort-level exploration using suitable TCGA/cBioPortal public data.
- A dashboard for cases, samples, variants, evidence, biomarkers, QC, and reports.
- Reproducible runs, audit history, automated tests, and containerized deployment.

### Product goals
1. Demonstrate practical cancer bioinformatics skills aligned with a Bioinformatician role.
2. Make every output traceable to source records, tool versions, reference builds, and rule versions.
3. Separate raw observations, external evidence, computed metrics, and human-curated interpretations.
4. Make the pipeline modular so new annotation sources and variant classes can be added safely.
5. Provide a polished dashboard that explains results rather than presenting unexplained scores.

### Non-goals for the initial project
- Clinical diagnosis or treatment recommendations.
- Automatic prescribing or definitive pathogenicity claims.
- Replacing a molecular pathologist, geneticist, oncologist, or clinical laboratory.
- Claiming full ACMG/AMP or AMP/ASCO/CAP compliance without implementing and validating the applicable criteria and governance.
- Calling a sample MSI-high based only on a generic VCF without a suitable MSI method and input.
- Calculating TMB without a known callable territory, assay scope, and documented variant filters.

---

## 2. User roles and main workflows

### Roles
- **Research administrator:** manages users, projects, reference datasets, pipeline configuration, and access.
- **Bioinformatician/analyst:** uploads data, launches analysis, reviews QC, examines variants, and prepares research reports.
- **Curator/reviewer:** reviews evidence and records a human-reviewed interpretation with rationale.
- **Read-only viewer:** views authorized cases and reports.
- **System operator:** monitors jobs, logs, database health, and pipeline versions.

For a solo portfolio MVP, implement Admin, Analyst, Reviewer, and Viewer permissions. Enforce authorization on the API, not only in the UI.

### Core workflow
1. Create a research project and case.
2. Register a sample and sample type (tumor, normal, germline, or other explicitly defined type).
3. Upload a VCF and metadata; optionally attach QC metrics and assay information.
4. Validate file format, reference build, sample identity, and required metadata.
5. Create an immutable analysis run with a configuration snapshot.
6. Normalize/validate variants and annotate them.
7. Retrieve external evidence and record source versions and retrieval timestamps.
8. Compute eligible biomarkers, with clear “not computable” states when prerequisites are absent.
9. Prioritize variants using transparent filters and evidence; do not silently discard records.
10. Review variants and record reviewer notes and interpretation status.
11. Generate a report containing findings, evidence, limitations, and provenance.
12. Preserve an audit trail for uploads, configuration changes, review actions, and exports.

---

## 3. Functional requirements

### 3.1 Case and sample management
- Create, edit, archive, and search research projects and cases.
- Associate one or more samples with a case.
- Sample metadata: sample identifier, sample type, collection/source label (optional), assay/platform, tumor type, disease ontology term, tissue/site, purity (if known), ploidy (if known), reference genome, sequencing panel/exome/genome, and consent/data-use category where applicable.
- Avoid storing direct identifiers or unnecessary patient information. Use synthetic IDs.
- Support paired tumor-normal relationships.
- Track sample file checksums and upload metadata.

### 3.2 File ingestion and validation
- Initial formats: VCF 4.x, compressed VCF (`.vcf.gz`) and tabix index where applicable.
- Optional future formats: MAF, BED, CNV TSV, fusion TSV, BAM/CRAM only if storage and processing resources are available.
- Validate header, sample columns, contigs, reference build, INFO/FORMAT fields, and file integrity.
- Reject unsupported or malformed files with actionable error messages.
- Store raw uploads in object storage or a development filesystem; store metadata and checksums in PostgreSQL.
- Do not put large genomic files directly into relational database rows.
- Use asynchronous background jobs for long-running processing.

### 3.3 Variant normalization and annotation
- Normalize variants against a declared reference genome using a reproducible toolchain (e.g., `bcftools norm`).
- Use Ensembl VEP for consequence/transcript annotation; pin VEP version, cache release, plugins, and reference assembly.
- Capture chromosome, position, reference allele, alternate allele, normalized representation, gene, transcript, consequence, protein change, coding change, canonical status, and relevant annotations.
- Preserve original input record and normalized representation.
- Support GRCh38 as the recommended default; document any GRCh37 support separately.
- Never mix reference builds silently.
- Maintain stable variant identity using assembly + normalized chromosome/position/ref/alt.

### 3.4 Evidence aggregation
Each evidence record must contain:
- Source name and source record identifier.
- Source URL or accession where permitted.
- Retrieved-at timestamp and source release/version if available.
- Evidence category (clinical significance, population frequency, somatic observation, therapeutic association, functional evidence, etc.).
- Disease/tumor context.
- Evidence statement and evidence level/criteria as provided by source.
- Raw source payload or a minimally transformed, licensed-safe representation.
- Parser version and provenance.

Sources:
- **ClinVar:** germline/clinical assertions, review status, condition, submitter, accession, date.
- **gnomAD:** population allele frequency and relevant subpopulation frequency where available; treat as population evidence, not a clinical classification.
- **CIViC:** community-curated clinical evidence for cancer variants; preserve evidence type, disease, therapy, direction, and evidence level.
- **COSMIC:** somatic mutation observations and cancer context; use only under applicable access/licensing conditions. Do not redistribute restricted data.
- **OncoKB:** actionable cancer knowledge; integrate only with valid access and according to its license/terms. If access is unavailable, implement a provider interface and a clearly labeled mock/demo adapter rather than scraping or fabricating data.
- **TCGA/cBioPortal:** cohort-level context and research validation; comply with data-use terms and cite study/cohort identifiers.

### 3.5 Variant prioritization and interpretation
- Separate technical quality filters from biological/clinical evidence.
- Show all variants, including filtered variants, with filter reason and QC status.
- Provide configurable prioritization criteria such as consequence class, allele frequency, read depth, allele fraction, quality, gene list, tumor context, and evidence availability.
- For germline variants, provide an evidence display that can support expert review under ACMG/AMP concepts. Do not automatically claim a final ACMG classification unless the relevant criteria, strengths, caveats, and validation are implemented.
- For somatic variants, support a transparent AMP/ASCO/CAP-style tiering workflow. Store tier, rationale, disease context, evidence references, and reviewer status separately.
- Clearly distinguish “automated candidate prioritization” from “expert-reviewed interpretation.”
- Make criteria configurable and versioned; every run records the exact rule-set version.
- Provide an “insufficient evidence” or “not assessed” state rather than forcing a classification.

### 3.6 Biomarkers
**TMB**
- Calculate only when the assay territory/callable megabases and variant inclusion/exclusion criteria are known.
- Document numerator, denominator, filters, panel/exome scope, germline handling, synonymous/non-synonymous policy, and any exclusions.
- Display value, units (mutations/Mb), method/version, input scope, and limitations.
- If required metadata is missing, return `NOT_COMPUTABLE` with a reason.

**MSI**
- MSI requires a suitable validated upstream method and appropriate input (e.g., sequencing data and assay context supported by that tool).
- Treat MSI status as imported/derived from a dedicated tool unless a separately validated implementation is built.
- Store tool name/version, input type, QC, score, thresholds, and result category.
- Do not infer MSI status from a standard small-variant VCF alone.
- Return `NOT_AVAILABLE` or `NOT_COMPUTABLE` when prerequisites are absent.

**Other future biomarkers**
- HRD, mutational signatures, HLA/neoantigen-related analysis, and pharmacogenomic features should be separate modules with their own data requirements and validation.

### 3.7 CNVs, structural variants, and fusions
- MVP: design database and API contracts, but implement only if reliable example datasets and tool outputs are available.
- CNV module: import output from a suitable caller (e.g., FACETS, CNVkit, or GATK CNV) and preserve caller/version/segments.
- SV module: import VCF/BEDPE from a defined caller and preserve breakpoints and confidence.
- Fusion module: import validated output from a suitable fusion caller (e.g., Arriba or STAR-Fusion) and retain supporting evidence.
- Do not claim raw VCF small-variant processing detects all CNVs/SVs/fusions.

### 3.8 Gene–drug evidence
- Match gene/variant/disease context to curated therapy evidence.
- Display therapy name, alteration, disease context, evidence level, direction (sensitivity/resistance/unknown), source, and source date/version.
- Clearly label evidence as research information and not a treatment recommendation.
- Never generate personalized treatment advice or prescribe medication.

### 3.9 Reports
- HTML/PDF research report including:
  - Project/case/sample pseudonymous identifiers.
  - Assay and reference build.
  - Analysis run ID, timestamp, pipeline version, and configuration.
  - QC summary and input checksum.
  - Variant summary and detailed variant table.
  - External evidence with source links/accessions.
  - Biomarker results or explicit reasons unavailable.
  - Reviewer notes/status.
  - Limitations, disclaimers, and reproducibility details.
- Export CSV/TSV and JSON for machine-readable outputs.
- Report must state that it is not for clinical use.

### 3.10 Dashboard
Design a responsive, accessible dashboard. Desktop-first for analyst workflow, responsive on tablet/mobile.

**A. Overview**
- Counts of cases, samples, analysis runs, variants, jobs pending/failed/completed.
- Recent activity and pipeline health.
- Quick actions: New case, Upload VCF, Start analysis.
- Filters by project, tumor type, sample type, date, and run status.

**B. Case workspace**
- Case header with pseudonymous ID, disease/tumor context, project, and status.
- Tabs: Summary, Samples, Analyses, Variants, Biomarkers, Reports, Audit.
- Sample cards show sample type, assay, reference build, and QC state.
- Paired tumor/normal relationship visualization where applicable.

**C. Upload and analysis wizard**
- Drag-and-drop VCF upload.
- Metadata form and reference build selector.
- Preflight validation report.
- Pipeline profile selection (MVP default profile).
- Run confirmation with estimated stages, not fabricated runtime.
- Live job state: queued, validating, normalizing, annotating, evidence aggregation, biomarkers, report generation, completed/failed.

**D. Variant explorer**
- Search by gene, HGVS, chromosome/position, consequence, ClinVar accession, or variant ID.
- Filters: sample, tumor type, consequence, quality, allele fraction, ClinVar significance, evidence availability, review status, tier.
- Table columns: gene, variant, consequence, protein change, VAF, depth, ClinVar, gnomAD AF, cancer evidence, tier/review status.
- Variant detail drawer/page:
  - Normalized variant and transcript details.
  - Technical metrics.
  - ClinVar assertions.
  - gnomAD frequencies.
  - CIViC/COSMIC/OncoKB evidence where available.
  - Gene–drug evidence.
  - Cohort context.
  - Rule-set result and explanation.
  - Reviewer notes and history.
- Allow export of filtered results.

**E. Biomarker panel**
- TMB card with value, method, denominator, filters, and QC.
- MSI card with result, method, score/threshold, and provenance.
- Explicit states: Available, Not computed, Not computable, Failed, Not available.
- Never use green “positive” badges that could be mistaken for clinical confirmation; use neutral, descriptive status labels.

**F. Evidence browser**
- Search evidence across sources.
- Filter by source, disease, gene, alteration, evidence type, level, and date.
- Show provenance and source link for every item.
- Clearly indicate stale, missing, or unavailable source data.

**G. Review workspace**
- Analyst candidate prioritization and reviewer decision separated.
- Reviewer can set: Pending review, Reviewed, Needs more evidence, Not assessed.
- Require rationale for changes to reviewed interpretation.
- Show previous values and user/time in audit history.
- No one-click “approve treatment” or clinical recommendation action.

**H. Reports**
- List generated reports with version, run ID, created date, and export options.
- Preview report before export.
- Include source citations, limitations, and reproducibility metadata.

**I. Admin/settings**
- Users and roles.
- Reference datasets and versions.
- Pipeline profiles and rule-set versions.
- Job queue and error logs.
- System health and audit log.
- Secrets must never be visible in the UI.

**Visual design direction**
- Professional precision-oncology research software.
- Clean light theme with optional dark mode.
- Neutral backgrounds, restrained blue/teal accent, high contrast, clear typography.
- Dense but readable data tables, sticky headers, column visibility controls, pagination.
- Avoid decorative DNA imagery that reduces usable space.
- Use charts only where they help: variant consequence distribution, evidence-source distribution, sample QC, and cohort frequency.
- All charts must show denominators and explain data scope.
- Include loading, empty, error, stale-data, and permission-denied states.
- Accessibility: keyboard navigation, visible focus, semantic labels, sufficient contrast, screen-reader-friendly tables.

---

## 4. Technical architecture

### 4.1 Recommended architecture
Start as a modular monolith with independently testable modules. Do not begin with microservices.

```text
                 ┌─────────────────────────────┐
                 │       Next.js Dashboard     │
                 │ Cases / Samples / Variants  │
                 │ Biomarkers / Reports        │
                 └──────────────┬──────────────┘
                                │ HTTPS / JSON
                 ┌──────────────▼──────────────┐
                 │          FastAPI            │
                 │ Auth / RBAC / Validation    │
                 │ Cases / Samples / Variants  │
                 │ Evidence / Reports / Admin  │
                 └──────┬───────────────┬──────┘
                        │               │
              ┌─────────▼──────┐  ┌─────▼─────────────┐
              │ PostgreSQL     │  │ Job Queue         │
              │ Metadata       │  │ Redis + Celery    │
              │ Results        │  │ or RQ             │
              │ Audit          │  └─────┬─────────────┘
              └────────────────┘        │
                                  ┌─────▼─────────────┐
                                  │ Pipeline Workers  │
                                  │ bcftools / VEP    │
                                  │ Evidence adapters │
                                  │ Biomarker modules │
                                  └─────┬─────────────┘
                                        │
                              ┌─────────▼──────────┐
                              │ File/Object Store  │
                              │ VCF / outputs      │
                              │ Reports / logs     │
                              └────────────────────┘
```

### 4.2 Backend modules
- `auth`: authentication, sessions, password reset, RBAC.
- `projects`: research projects and membership.
- `cases`: case metadata and lifecycle.
- `samples`: sample metadata and pairing.
- `uploads`: upload validation, checksums, storage.
- `analyses`: run configuration, lifecycle, status.
- `variants`: normalized variants and sample observations.
- `annotation`: VEP and annotation adapters.
- `evidence`: ClinVar, gnomAD, CIViC, COSMIC, OncoKB provider interfaces.
- `interpretation`: prioritization, evidence summaries, tiering framework.
- `biomarkers`: TMB and MSI modules.
- `cohorts`: TCGA/cBioPortal study metadata and comparison.
- `reports`: report assembly and export.
- `review`: reviewer decisions and notes.
- `audit`: append-only audit events.
- `admin`: pipeline profiles, reference data versions, job health.

### 4.3 Pipeline stages
1. `INGESTED`
2. `VALIDATING`
3. `NORMALIZING`
4. `ANNOTATING`
5. `EVIDENCE_AGGREGATION`
6. `BIOMARKER_ANALYSIS`
7. `PRIORITIZATION`
8. `REPORTING`
9. `COMPLETED` or `FAILED`

Every stage records start/end time, status, tool version, parameters, input/output checksums, and error details. Make stages restartable and idempotent where practical.

### 4.4 Recommended stack
| Layer | Recommendation | Notes |
|---|---|---|
| Language | Python 3.11 or 3.12 | Pin exact supported version |
| API | FastAPI + Pydantic | OpenAPI docs |
| ORM/migrations | SQLAlchemy 2 + Alembic | Avoid ad hoc schema changes |
| Database | PostgreSQL 16+ | JSONB for source payload snapshots where appropriate |
| Queue | Redis + Celery or RQ | Background analysis jobs |
| Frontend | Next.js + TypeScript | App Router |
| UI | Tailwind CSS + shadcn/ui | Accessible components |
| Tables | TanStack Table | Filtering/sorting/pagination |
| Charts | Recharts | Limited, explanatory charts |
| Genomics | bcftools, htslib, cyvcf2, pysam, Ensembl VEP | Pin versions and reference data |
| Workflow | Snakemake or Nextflow (optional) | Add once pipeline complexity justifies it |
| Storage | Local filesystem for development; S3-compatible object storage for deployment | Never store large VCFs in DB |
| Reports | Jinja2 + WeasyPrint or ReportLab | HTML preview + PDF |
| Tests | pytest, httpx, Playwright | Unit, integration, E2E |
| Quality | Ruff, mypy, pre-commit | Lint/type checks |
| Containers | Docker + Compose | Reproducible local setup |
| CI | GitHub Actions | Test, lint, build, security checks |
| Observability | Structured logs; Prometheus/Grafana optional | Avoid logging sensitive genomic payloads |

Use compatible, pinned versions and verify tool compatibility before locking dependencies.

---

## 5. Database design

Use PostgreSQL. Keep raw genomic files in object storage and store metadata, normalized records, evidence, and analysis results in relational tables.

### 5.1 Main entities
- `users`
- `roles`
- `user_roles`
- `projects`
- `project_members`
- `cases`
- `samples`
- `sample_relationships`
- `files`
- `analysis_runs`
- `pipeline_profiles`
- `pipeline_stages`
- `reference_datasets`
- `variants`
- `sample_variants`
- `variant_annotations`
- `evidence_sources`
- `variant_evidence`
- `biomarker_results`
- `gene_drug_evidence`
- `cohort_studies`
- `cohort_observations`
- `review_decisions`
- `review_notes`
- `reports`
- `audit_events`

### 5.2 Suggested relationships
```text
Project 1 ── N Case
Case 1 ── N Sample
Sample 1 ── N File
Sample 1 ── N AnalysisRun
AnalysisRun 1 ── N PipelineStage
AnalysisRun N ── N Variant (through SampleVariant / run association)
Variant 1 ── N VariantAnnotation
Variant 1 ── N VariantEvidence
Sample 1 ── N BiomarkerResult
Variant 1 ── N ReviewDecision
Case 1 ── N Report
User 1 ── N AuditEvent
```

### 5.3 Important schema fields
**projects**
- `id UUID PK`
- `name`
- `description`
- `data_use_category`
- `created_at`, `updated_at`

**cases**
- `id UUID PK`
- `project_id FK`
- `case_code` (unique within project; pseudonymous)
- `tumor_type`
- `disease_ontology_id`
- `status`
- `created_at`, `updated_at`

**samples**
- `id UUID PK`
- `case_id FK`
- `sample_code`
- `sample_type` enum (`TUMOR`, `NORMAL`, `GERMLINE`, `OTHER`)
- `assay_type`
- `reference_build`
- `panel_name`
- `callable_bases` nullable
- `tumor_purity` nullable
- `created_at`

**files**
- `id UUID PK`
- `sample_id FK`
- `file_type`
- `storage_key`
- `sha256`
- `size_bytes`
- `reference_build`
- `uploaded_by`
- `created_at`
- `validation_status`

**analysis_runs**
- `id UUID PK`
- `sample_id FK`
- `pipeline_profile_id FK`
- `status`
- `pipeline_version`
- `config_snapshot JSONB`
- `started_at`, `finished_at`
- `created_by`
- `error_summary` nullable

**variants**
- `id UUID PK`
- `assembly`
- `chromosome`
- `position BIGINT`
- `reference_allele`
- `alternate_allele`
- `normalized_key` UNIQUE
- `variant_class`
- `created_at`

**sample_variants**
- `id UUID PK`
- `analysis_run_id FK`
- `sample_id FK`
- `variant_id FK`
- `depth`
- `ref_depth`
- `alt_depth`
- `allele_fraction`
- `quality`
- `filter_status`
- `filter_reason`
- `raw_record JSONB` optional

**variant_annotations**
- `id UUID PK`
- `variant_id FK`
- `analysis_run_id FK`
- `gene_symbol`
- `transcript_id`
- `consequence`
- `hgvs_c`
- `hgvs_p`
- `protein_position`
- `annotation_source`
- `annotation_version`
- `payload JSONB`

**evidence_sources**
- `id UUID PK`
- `name`
- `release_version`
- `retrieved_at`
- `terms_url`
- `status`

**variant_evidence**
- `id UUID PK`
- `variant_id FK`
- `evidence_source_id FK`
- `source_record_id`
- `evidence_type`
- `disease_context`
- `therapy`
- `evidence_level`
- `assertion`
- `source_url`
- `payload JSONB`
- `parser_version`
- `retrieved_at`

**biomarker_results**
- `id UUID PK`
- `analysis_run_id FK`
- `sample_id FK`
- `biomarker_type` (`TMB`, `MSI`, future types)
- `status` (`AVAILABLE`, `NOT_COMPUTABLE`, `NOT_AVAILABLE`, `FAILED`)
- `value` nullable
- `unit` nullable
- `method`
- `method_version`
- `parameters JSONB`
- `limitations`
- `created_at`

**review_decisions**
- `id UUID PK`
- `variant_id FK`
- `analysis_run_id FK`
- `review_status`
- `classification` nullable
- `tier` nullable
- `rationale`
- `reviewed_by`
- `reviewed_at`
- `rule_set_version`

**audit_events**
- `id UUID PK`
- `actor_id`
- `action`
- `entity_type`
- `entity_id`
- `before_state JSONB`
- `after_state JSONB`
- `created_at`
- `request_id`

### 5.4 Database engineering requirements
- UUID primary keys.
- Foreign keys and appropriate unique constraints.
- Indexes on case/sample IDs, normalized variant key, gene symbol, chromosome/position, run status, source record ID, and timestamps.
- Check constraints for allele fraction ranges and valid states.
- Use database migrations (Alembic).
- Use transactions for state changes and report generation metadata.
- Avoid storing secrets or direct patient identifiers.
- Implement project-level access checks in API queries.
- Add row-level security only if its operational complexity is justified; document and test policies.
- Use append-only audit semantics for audit events.
- Define retention and deletion rules for uploaded genomic files.

---

## 6. Dataset and reference resources

Use public, permitted, and preferably small demonstration datasets first. Never upload identifiable or restricted patient data to a public repository.

| Resource | Use | Access / caution |
|---|---|---|
| ClinVar | Germline clinical assertions | NCBI public downloads/API; preserve review status and condition |
| gnomAD | Population allele frequencies | Public browser/downloads subject to current terms and data version |
| CIViC | Cancer clinical evidence | Open community resource; use official downloads/API and cite version |
| COSMIC | Somatic mutation evidence | Registration/licensing may apply; do not redistribute restricted content |
| OncoKB | Therapeutic/actionability evidence | Access and license restrictions; use authorized API/data only |
| TCGA via GDC | Public cancer cohort data | Check access tier and data-use requirements; use open data for portfolio |
| cBioPortal | Study/cohort exploration | Use public studies and official APIs/downloads under terms |
| Ensembl VEP cache | Consequence/transcript annotation | Match cache to VEP version and assembly |
| GRCh38 reference | Reference genome | Use a documented provider and checksum |
| Synthetic VCF | Safe reproducible tests | Create with documented variants and expected annotations |

### Dataset strategy
**Phase A — Synthetic fixtures**
- Build tiny VCFs with known, documented variants for unit tests.
- Include SNV, insertion, deletion, multiallelic, missing genotype, low-depth, and filtered records.
- Include both valid and intentionally invalid files.
- Use synthetic sample identifiers only.

**Phase B — Public examples**
- Select one public cancer study from cBioPortal or TCGA.
- Download only the minimum data needed for a reproducible demo.
- Record study ID, file URLs/accessions, download date, license/data-use notes, and checksums.
- Avoid redistributing source data unless terms explicitly allow it.

**Phase C — Benchmark/validation set**
- Use well-characterized public reference materials or benchmark datasets where licensing permits.
- Define expected results and acceptance criteria before evaluating.
- Compare pipeline output against source truth, not against its own generated output.

### Dataset manifest
Every dataset must have a `manifest.yaml` containing:
- Dataset name and provider.
- Version/release.
- URL/accession.
- Download date.
- Reference assembly.
- File checksum.
- License/data-use restrictions.
- Intended use.
- Known limitations.

---

## 7. API design

Use `/api/v1`. Generate and maintain OpenAPI documentation.

### Core endpoints
```text
POST   /api/v1/auth/login
POST   /api/v1/projects
GET    /api/v1/projects
GET    /api/v1/projects/{project_id}

POST   /api/v1/cases
GET    /api/v1/cases
GET    /api/v1/cases/{case_id}
PATCH  /api/v1/cases/{case_id}

POST   /api/v1/cases/{case_id}/samples
GET    /api/v1/samples/{sample_id}

POST   /api/v1/samples/{sample_id}/files
GET    /api/v1/files/{file_id}
POST   /api/v1/files/{file_id}/validate

POST   /api/v1/samples/{sample_id}/analyses
GET    /api/v1/analyses/{analysis_id}
GET    /api/v1/analyses/{analysis_id}/stages
POST   /api/v1/analyses/{analysis_id}/retry

GET    /api/v1/analyses/{analysis_id}/variants
GET    /api/v1/variants/{variant_id}
GET    /api/v1/variants/{variant_id}/evidence
POST   /api/v1/variants/{variant_id}/reviews

GET    /api/v1/analyses/{analysis_id}/biomarkers
GET    /api/v1/cases/{case_id}/reports
POST   /api/v1/analyses/{analysis_id}/reports

GET    /api/v1/admin/pipeline-profiles
GET    /api/v1/admin/reference-datasets
GET    /api/v1/admin/jobs
GET    /api/v1/admin/audit-events
```

### API conventions
- Pydantic request/response schemas.
- Pagination for lists.
- Consistent error format with code, message, and request ID.
- Input validation and file-size limits.
- Authentication and role-based authorization.
- Rate limiting for expensive or externally connected endpoints.
- Idempotency keys for analysis creation/retry where appropriate.
- Do not expose raw internal paths or secrets.
- Use signed, time-limited download URLs for object storage in deployment.

---

## 8. Security, privacy, and governance

- Use synthetic/pseudonymous data in development and demos.
- Do not commit VCFs, BAMs, CRAMs, credentials, tokens, or patient data.
- Add `.gitignore` and secret scanning.
- Store secrets in environment variables or a secret manager; provide `.env.example` with placeholders only.
- Enforce authentication and authorization on every protected API route.
- Validate file content and size; do not trust filename or MIME type.
- Run pipeline tools in isolated containers with resource limits.
- Prevent path traversal and command injection; use subprocess argument arrays, never shell-concatenated user input.
- Restrict outbound network access from workers where possible.
- Encrypt data in transit; use encrypted storage in deployment.
- Log metadata and error codes, not genomic contents or secrets.
- Add audit records for uploads, exports, review changes, and administrative actions.
- Define data retention, deletion, backup, and restore procedures.
- Add dependency and container vulnerability scanning.
- Provide a privacy notice and research-use disclaimer.
- Review dataset terms before downloading, using, or redistributing.

---

## 9. Testing and quality strategy

### Unit tests
- VCF parsing and validation.
- Variant normalization identity.
- Annotation parsing.
- Evidence source parsing and provenance.
- TMB numerator/denominator and filter policy.
- MSI import validation and unavailable states.
- Tiering/prioritization rule behavior.
- Report content and disclaimer.
- Permission checks.

### Integration tests
- PostgreSQL migrations.
- Upload → validation → analysis job → results.
- Evidence adapter with recorded fixtures/mocks.
- Failed job and retry behavior.
- Report generation and download authorization.
- Audit event creation.

### End-to-end tests
- Login.
- Create project/case/sample.
- Upload synthetic VCF.
- Start analysis.
- View variants/evidence.
- Record reviewer note.
- Generate and download report.

### Scientific validation
- Use independent known truth sets.
- Define sensitivity/precision or concordance metrics only where appropriate.
- Record tool versions and parameters.
- Compare annotation results with trusted references.
- Test edge cases and no-call conditions.
- Never claim clinical validation based only on software tests.

### Quality gates
- Ruff lint and format.
- mypy (or pyright) on typed modules.
- pytest with coverage thresholds appropriate to maturity.
- Frontend lint/typecheck/build.
- Database migration check.
- Docker build.
- Secret/dependency scanning.
- E2E smoke test for release candidates.

---

## 10. Repository structure

```text
oncointerpret/
├── README.md
├── PROJECT_SPEC.md
├── MASTER_PROMPT.md
├── LICENSE
├── .gitignore
├── .env.example
├── docker-compose.yml
├── Makefile
├── docs/
│   ├── architecture.md
│   ├── database-design.md
│   ├── data-dictionary.md
│   ├── pipeline-methods.md
│   ├── dataset-manifest-template.yaml
│   ├── security-and-privacy.md
│   ├── validation-plan.md
│   ├── api-contracts.md
│   └── dashboard-ux.md
├── apps/
│   ├── api/
│   │   ├── app/
│   │   │   ├── main.py
│   │   │   ├── core/
│   │   │   ├── auth/
│   │   │   ├── projects/
│   │   │   ├── cases/
│   │   │   ├── samples/
│   │   │   ├── uploads/
│   │   │   ├── analyses/
│   │   │   ├── variants/
│   │   │   ├── annotation/
│   │   │   ├── evidence/
│   │   │   ├── interpretation/
│   │   │   ├── biomarkers/
│   │   │   ├── cohorts/
│   │   │   ├── reports/
│   │   │   ├── review/
│   │   │   ├── audit/
│   │   │   └── admin/
│   │   ├── migrations/
│   │   └── tests/
│   └── web/
│       ├── app/
│       ├── components/
│       ├── features/
│       ├── lib/
│       └── tests/
├── pipeline/
│   ├── workflows/
│   ├── stages/
│   ├── adapters/
│   ├── schemas/
│   ├── fixtures/
│   └── tests/
├── workers/
├── scripts/
├── datasets/
│   ├── README.md
│   ├── manifests/
│   └── synthetic/
├── reports/
│   └── templates/
└── .github/
    └── workflows/
```

---

## 11. Milestone roadmap — complete project

Plan for a portfolio-grade build over approximately 8–12 weeks, depending on available time, hardware, and data access. The estimates are planning targets, not guarantees. Keep the MVP usable at every milestone.

### M0 — Project definition and environment (2–3 days)
**Deliverables**
- Finalize scope, user stories, architecture, and safety boundaries.
- Create repository and branch strategy.
- Add README, project spec, `.gitignore`, `.env.example`, license decision.
- Docker Compose for PostgreSQL and Redis.
- Python and Node toolchain pinned.
- CI skeleton.

**Acceptance**
- Fresh clone can start dependencies.
- No secrets or genomic files committed.
- CI runs lint/typecheck/test placeholders successfully.

### M1 — Database and API foundation (4–6 days)
**Deliverables**
- FastAPI application structure.
- PostgreSQL connection and Alembic migrations.
- Users, roles, projects, cases, samples, files, audit tables.
- Authentication and RBAC.
- OpenAPI docs.
- Basic dashboard shell and navigation.

**Acceptance**
- Create/read/update project, case, and sample through API.
- Role restrictions tested.
- Migrations work from an empty database.

### M2 — Upload, validation, and storage (4–6 days)
**Deliverables**
- VCF upload endpoint and dashboard upload wizard.
- Local development storage abstraction.
- SHA-256 checksums.
- VCF header/sample/reference validation.
- File status and error reporting.
- Upload audit events.

**Acceptance**
- Valid synthetic VCF accepted.
- Invalid VCF rejected with useful message.
- File checksum stored.
- Unauthorized user cannot access file.

### M3 — Variant parsing and normalization (5–7 days)
**Deliverables**
- bcftools normalization wrapper.
- cyvcf2/pysam parsing.
- GRCh38 configuration and reference checks.
- Normalized variant identity and sample-level observations.
- Preserve original records and filtering reasons.

**Acceptance**
- SNVs, indels, multiallelic records and filtered records tested.
- Repeat run produces stable normalized keys.
- Reference build mismatch is blocked.

### M4 — VEP annotation (4–7 days)
**Deliverables**
- VEP adapter and pinned configuration.
- Transcript/consequence annotations.
- Tool/cache version capture.
- Annotation result persistence.
- Variant detail API and dashboard page.

**Acceptance**
- Fixture variants annotated reproducibly.
- Missing transcript/consequence fields handled.
- Annotation version appears in run provenance.

### M5 — Evidence integrations (7–12 days)
**Deliverables**
- Provider interface and normalized evidence schema.
- ClinVar adapter.
- gnomAD adapter.
- CIViC adapter.
- COSMIC adapter only if permitted access is available.
- OncoKB adapter only with authorized access; otherwise mock provider clearly labeled.
- Source version/retrieval timestamps and provenance.
- Evidence browser UI.

**Acceptance**
- Adapter tests use recorded, permitted fixtures.
- Missing/unavailable sources do not crash pipeline.
- Every evidence item has source and provenance.
- No fabricated clinical evidence.

### M6 — Prioritization and interpretation (5–8 days)
**Deliverables**
- Configurable quality and consequence filters.
- Candidate prioritization rules.
- Germline evidence display informed by ACMG/AMP concepts.
- Somatic tiering workflow informed by AMP/ASCO/CAP framework.
- Versioned rule sets and explanation output.
- Reviewer workflow and audit trail.

**Acceptance**
- Rules have tests and documented rationale.
- Candidate prioritization is not mislabeled as final clinical classification.
- Reviewer changes require rationale.
- Insufficient evidence state supported.

### M7 — Biomarkers (5–8 days)
**Deliverables**
- TMB module with explicit callable territory and filtering policy.
- TMB `NOT_COMPUTABLE` state and explanation.
- MSI result import interface and provenance.
- MSI tool integration only after choosing a suitable method and test data.
- Biomarker dashboard panel.

**Acceptance**
- TMB tests cover denominator, filtering, and missing metadata.
- MSI cannot be inferred from a generic VCF.
- Every biomarker result records method/version and limitations.

### M8 — Cohort context, CNV/SV/fusions (optional advanced milestone, 7–14 days)
**Deliverables**
- Public cohort metadata integration through cBioPortal/TCGA where permitted.
- Cohort-level frequency/context visualization.
- Import adapters for CNV, SV, and fusion caller outputs.
- Explicit caller/version/provenance.
- Variant detail UI extensions.

**Acceptance**
- Public study IDs and dataset provenance are visible.
- Imported alteration classes are not misrepresented as detected by the small-variant pipeline.
- Unsupported data types fail safely.

### M9 — Reports and dashboard completion (6–9 days)
**Deliverables**
- Overview dashboard.
- Case workspace.
- Variant explorer and detail view.
- Evidence browser.
- Biomarker panel.
- Review workspace.
- Report preview and PDF/JSON/CSV export.
- Empty/loading/error states and responsive layouts.

**Acceptance**
- Analyst can complete end-to-end demo from case creation to report.
- Report contains provenance and research-use disclaimer.
- UI permissions mirror API permissions.

### M10 — Validation, security, deployment, documentation (7–12 days)
**Deliverables**
- Unit/integration/E2E test suites.
- Benchmark/validation report using independent public truth data where available.
- Security review and dependency scanning.
- Docker production profile.
- Deployment guide.
- Architecture diagrams and data dictionary.
- Demo dataset manifest.
- Screenshots/GIFs of dashboard.
- Final README and technical walkthrough.

**Acceptance**
- Reproducible setup from documented instructions.
- CI green.
- Backup/restore procedure tested.
- No sensitive data in repository or logs.
- Scientific limitations are explicit.
- Demo can be run without paid database credentials by using permitted sources and clearly labeled fixtures.

### Suggested weekly sequence
| Week | Target |
|---|---|
| 1 | M0–M1 |
| 2 | M2 |
| 3 | M3 |
| 4 | M4 |
| 5–6 | M5 |
| 7 | M6 |
| 8 | M7 |
| 9 | M8 (if feasible) |
| 10 | M9 |
| 11–12 | M10 and polish |

---

## 12. Definition of done

The project is portfolio-ready when:
- A new user can start it using documented commands.
- A synthetic VCF can be uploaded and processed end-to-end.
- Variant annotations and evidence are traceable.
- TMB is calculated only with valid inputs and a documented method.
- MSI is handled through an appropriate method or explicitly marked unavailable.
- Candidate prioritization explains why each variant is surfaced.
- Human review is separate from automated output.
- Dashboard covers cases, samples, runs, variants, evidence, biomarkers, review, and reports.
- PDF/JSON/CSV exports include provenance and disclaimers.
- Database migrations and automated tests pass.
- CI runs on every pull request.
- Data sources and licensing constraints are documented.
- No claim of clinical validation or diagnostic use is made.

## 13. Demo scenario

Create a synthetic research project:
- Project: `Demo Precision Oncology`
- Case: `CASE-DEMO-001`
- Tumor context: one selected cancer type, clearly marked as a synthetic demonstration.
- Samples: `SAMPLE-TUMOR-001` and optional `SAMPLE-NORMAL-001`.
- Upload a tiny synthetic VCF with documented test variants.
- Run validation, normalization, VEP annotation, and evidence aggregation.
- Show variant explorer with source evidence.
- Show TMB as not computable if callable territory is not defined.
- Show MSI as not available unless a valid external result is supplied.
- Add a reviewer note.
- Generate a PDF report with all caveats.

The demo should favor correctness and traceability over impressive but unsupported clinical claims.

---

# 14. Master prompt for an AI coding agent

Copy the prompt below into your coding agent (ChatGPT Work, Claude Code, Cursor, Codex, or another repository-aware coding assistant). Give it access to the repository and terminal. The agent must work incrementally and must not pretend that commands or tests passed when they were not run.

## MASTER PROMPT — ONCOINTERPRET

You are the principal software architect, senior Python bioinformatics engineer, database engineer, and frontend engineer responsible for building **OncoInterpret**, a complete, reproducible, research-use-only cancer genomic variant annotation and interpretation platform.

### A. Mission
Build the project described in `PROJECT_SPEC.md`. Treat that file as the source of truth. Deliver a working, documented, tested application—not merely a plan, mockup, or collection of notebooks.

The platform must support:
- Project/case/sample management.
- Secure VCF upload, validation, checksums, and storage.
- Variant normalization and annotation using a pinned toolchain.
- Evidence adapters for ClinVar, gnomAD, CIViC, and optional COSMIC/OncoKB integrations subject to access and licensing.
- Transparent candidate prioritization and evidence display.
- TMB calculation only when all required assay/callable-territory metadata is available.
- MSI import/integration only through a suitable method and valid input; never infer MSI from a generic VCF.
- Extensible import architecture for CNVs, SVs, and fusions.
- Cohort context from permitted TCGA/cBioPortal public resources.
- Reviewer workflow, audit trail, and provenance.
- A polished Next.js dashboard and reproducible PDF/JSON/CSV reports.
- Docker-based development, CI, tests, and complete documentation.

### B. Non-negotiable scientific and safety rules
1. This is an educational/research prototype, not a clinical diagnostic product.
2. Never issue treatment recommendations, prescribe drugs, or claim a result is a diagnosis.
3. Label all output “Research use only — not for clinical decision-making.”
4. Distinguish automated candidate prioritization from expert-reviewed interpretation.
5. Do not claim ACMG/AMP or AMP/ASCO/CAP compliance unless the exact criteria and their implementation are documented, tested, and appropriately reviewed.
6. Never fabricate source records, evidence levels, database responses, variant annotations, benchmark results, or test outcomes.
7. If a source requires registration, license, API key, or special terms, implement a provider interface and a clearly labeled unavailable/mock mode. Do not scrape around access restrictions.
8. Never calculate TMB without a documented callable territory and defined variant inclusion policy. Return `NOT_COMPUTABLE` with a reason when prerequisites are absent.
9. Never infer MSI from an ordinary small-variant VCF. Use an appropriate validated upstream tool/result or return `NOT_AVAILABLE`.
10. Preserve source provenance, versions, retrieval timestamps, reference build, tool versions, parameters, and checksums.
11. Use synthetic or permitted public data only. Do not commit patient data or restricted datasets.
12. Do not silently mix GRCh37 and GRCh38.

### C. Required engineering principles
- Modular monolith first; avoid premature microservices.
- Python 3.11/3.12, FastAPI, Pydantic, SQLAlchemy 2, Alembic, PostgreSQL, Redis/Celery or RQ.
- Next.js + TypeScript, Tailwind, accessible UI components, TanStack Table, and a restrained charting library.
- bcftools, htslib, cyvcf2/pysam, and Ensembl VEP for genomics workflows where suitable.
- Docker Compose for local development.
- pytest, httpx, Playwright, Ruff, type checking, and GitHub Actions.
- Keep large genomic files outside PostgreSQL; store object keys and checksums in the database.
- Use migrations, foreign keys, constraints, indexes, typed schemas, structured logs, and audit events.
- Never concatenate user-controlled input into shell commands. Use safe subprocess argument arrays.
- Keep secrets out of source control and logs.
- API authorization must be enforced server-side.

### D. Work protocol — follow strictly
1. First inspect the repository, current branch, git status, existing files, installed toolchains, and available resources.
2. Read `PROJECT_SPEC.md` completely before implementing.
3. Produce a concise implementation plan with milestones, risks, and dependency decisions.
4. Do not overwrite existing user work. If the repository is non-empty, inspect before changing anything.
5. Implement one coherent milestone at a time.
6. Before each milestone, list intended files and behavior.
7. After each milestone:
   - Run formatting and lint checks.
   - Run relevant unit/integration tests.
   - Run type checks and frontend build where applicable.
   - Inspect `git diff` and `git status`.
   - Fix failures before moving forward.
   - Summarize exactly what changed and what remains.
8. Do not claim success unless the relevant command was actually executed and passed.
9. If an external dataset, API, or credential is unavailable, do not block the whole project. Implement a clean adapter interface, deterministic fixtures, and a documented unavailable state.
10. If a scientific or clinical method is ambiguous, stop and document the decision required. Do not invent a method.
11. Prefer small, reviewable commits with descriptive messages, but do not commit unless the user has asked you to or the environment's workflow explicitly requires it.
12. Maintain `PROJECT_SPEC.md` if implementation decisions change, and document deviations.
13. Keep the README accurate to the actual implemented state. Do not advertise unimplemented features as complete.
14. Never delete tests merely to make CI pass.
15. Do not add decorative functionality that compromises correctness or delays core workflows.

### E. Dashboard requirements
Build the dashboard as a real application connected to the API, not a static image.

Required pages:
- Login.
- Overview with cases, samples, analysis runs, job states, and recent activity.
- Projects list/detail.
- Case workspace with Summary, Samples, Analyses, Variants, Biomarkers, Reports, and Audit tabs.
- VCF upload and analysis wizard with validation feedback and job progress.
- Variant explorer with search, filters, sorting, pagination, and export.
- Variant detail page/drawer with normalized coordinates, transcript consequences, technical metrics, ClinVar, gnomAD, CIViC/COSMIC/OncoKB evidence where available, cohort context, rule explanation, and reviewer history.
- Biomarker page with TMB/MSI methods, provenance, and explicit unavailable/not-computable states.
- Evidence browser with filters and source provenance.
- Review workspace with reviewer rationale and audit history.
- Reports list, preview, and downloads.
- Admin pages for users/roles, pipeline profiles, reference datasets, jobs, and audit events.

Design:
- Professional precision-oncology research interface.
- Clean, high-contrast, responsive layout.
- Clear typography, neutral backgrounds, restrained blue/teal accents.
- Dense but readable tables, sticky headers, column controls, pagination.
- Accessible keyboard interactions and semantic labels.
- Include loading, empty, error, stale-source, and permission-denied states.
- Charts must show denominators and data scope.
- No misleading clinical “positive” or “actionable” signals without context.

### F. Database requirements
Implement the entities and relationships in `PROJECT_SPEC.md`, including users/roles, projects, cases, samples, sample relationships, files, analysis runs/stages, pipeline profiles, reference datasets, variants, sample variants, annotations, evidence sources, variant evidence, biomarkers, gene–drug evidence, cohort studies/observations, review decisions/notes, reports, and audit events.

Use UUIDs, constraints, indexes, timestamps, migrations, and JSONB only where appropriate. Store raw file content outside the database. Add tests for data integrity and authorization.

### G. Pipeline requirements
Implement an explicit, observable pipeline:
`INGESTED → VALIDATING → NORMALIZING → ANNOTATING → EVIDENCE_AGGREGATION → BIOMARKER_ANALYSIS → PRIORITIZATION → REPORTING → COMPLETED/FAILED`.

Each stage must record:
- Status and timestamps.
- Tool and version.
- Parameters/configuration.
- Input/output checksums or stable references.
- Error details when failed.
- Retry/idempotency behavior.

### H. Dataset policy
Start with synthetic VCF fixtures and documented expected outputs. Add permitted public resources only after recording source, version, accession/URL, download date, checksum, assembly, license, and intended use in a manifest. Never redistribute restricted COSMIC/OncoKB or other source data. Do not make the project dependent on a paid key for its basic demo.

### I. Delivery expectations
At completion, provide:
1. A working local setup guide.
2. A clean repository structure.
3. Database schema and migrations.
4. API documentation.
5. Functional dashboard.
6. Reproducible synthetic end-to-end demo.
7. Unit, integration, and E2E tests.
8. CI workflow.
9. Dataset manifest and source attribution.
10. Architecture, data dictionary, pipeline methods, security, and validation documentation.
11. Screenshots of the actual implemented dashboard.
12. A clear feature matrix: implemented, partial, planned, unavailable due to access.
13. Known limitations and next steps.

### J. First action
Do not start by generating all files at once. Inspect the repository and environment, read this specification, then propose a milestone-by-milestone implementation plan. Begin with M0 only after reporting the inspection findings. Wait for user approval before destructive changes, external data downloads with material costs, or deployment actions.

**End of master prompt.**

---

## 15. Suggested first development instruction

After placing this file in the repository as `PROJECT_SPEC.md` and extracting the master prompt into `MASTER_PROMPT.md`, give your coding agent this first task:

> Inspect the repository and local environment. Read `PROJECT_SPEC.md` and `MASTER_PROMPT.md`. Report the current state, identify conflicts or missing decisions, propose the exact M0 implementation plan, and list commands you intend to run. Do not modify files yet.

This keeps the project controlled, incremental, and auditable.


---

## Appendix A — Implementation decisions and deviations (added during implementation)

This appendix was appended by the implementation team; the original specification text above is unchanged. The authoritative, maintained list is `docs/DEVIATIONS.md`; verification status of each component is in `docs/VERIFICATION_STATUS.md`.

Summary: plain-CSS design system and hand-built SVG charts instead of Tailwind/shadcn/Recharts/TanStack Table (offline verifiability); RQ + ReportLab instead of Celery/WeasyPrint; a built-in VCF reader and normalizer (with an optional bcftools cross-check) instead of cyvcf2/pysam + bcftools-only; an offline gene-model reference annotator alongside the VEP adapter; dark default theme to match the supplied mock-up; annotations/evidence stored per sample-variant for exact run provenance; COSMIC/OncoKB are `LICENSE_REQUIRED` placeholders that return no records; HRD is `NOT_AVAILABLE`; CNV/fusion importers exist but are not integrated; dependency lockfiles must be generated on first install.
