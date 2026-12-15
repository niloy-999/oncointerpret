"""SQLAlchemy 2.0 models. Portable types: runs on PostgreSQL (production) and SQLite (local/tests).
Enumerations are CHECK-constrained strings (simpler migrations than native enums)."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import JSON, BigInteger, Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, LargeBinary, String, Text, UniqueConstraint, Uuid, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

JSONType = JSON().with_variant(JSONB(), "postgresql")
TS = DateTime(timezone=True)


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


SAMPLE_TYPES = ("TUMOR", "NORMAL", "GERMLINE", "OTHER")
USER_STATUSES = ("PENDING", "ACTIVE", "REJECTED", "SUSPENDED")
RUN_STATUSES = ("QUEUED", "RUNNING", "COMPLETED", "FAILED")
STAGE_STATUSES = ("PENDING", "RUNNING", "SUCCEEDED", "FAILED", "SKIPPED")
REVIEW_STATUSES = ("PENDING_REVIEW", "REVIEWED", "NEEDS_MORE_EVIDENCE", "NOT_ASSESSED")
DATASET_KINDS = ("REFERENCE_GENOME", "GENE_MODEL", "EVIDENCE_SNAPSHOT", "COHORT")


class Base(DeclarativeBase):
    pass


def pk() -> Mapped[uuid.UUID]:
    return mapped_column(Uuid, primary_key=True, default=uuid.uuid4)


def created() -> Mapped[datetime]:
    return mapped_column(TS, server_default=func.now(), nullable=False)


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = pk()
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(200))
    title: Mapped[str | None] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(300))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(16), default="ACTIVE", server_default="ACTIVE")  # PENDING | ACTIVE | REJECTED | SUSPENDED
    organization: Mapped[str | None] = mapped_column(String(200))
    signup_reason: Mapped[str | None] = mapped_column(Text)
    approved_at: Mapped[datetime | None] = mapped_column(TS)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(TS)
    last_login_at: Mapped[datetime | None] = mapped_column(TS)
    created_at: Mapped[datetime] = created()


class Role(Base):
    __tablename__ = "roles"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    description: Mapped[str | None] = mapped_column(String(200))


class UserRole(Base):
    __tablename__ = "user_roles"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role_id: Mapped[str] = mapped_column(ForeignKey("roles.id"), primary_key=True)


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[uuid.UUID] = pk()
    name: Mapped[str] = mapped_column(String(200), unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = created()


class ProjectMember(Base):
    __tablename__ = "project_members"
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(String(40), default="member")


class Case(Base):
    __tablename__ = "cases"
    __table_args__ = (UniqueConstraint("project_id", "case_code", name="uq_case_code_per_project"),)
    id: Mapped[uuid.UUID] = pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id"), index=True)
    case_code: Mapped[str] = mapped_column(String(64))
    tumor_type: Mapped[str | None] = mapped_column(String(200))
    disease_ontology_id: Mapped[str | None] = mapped_column(String(64))
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = created()


class Sample(Base):
    __tablename__ = "samples"
    __table_args__ = (UniqueConstraint("case_id", "sample_code", name="uq_sample_code_per_case"), CheckConstraint(_in("sample_type", SAMPLE_TYPES), name="ck_sample_type"))
    id: Mapped[uuid.UUID] = pk()
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    sample_code: Mapped[str] = mapped_column(String(64))
    sample_type: Mapped[str] = mapped_column(String(16))
    assay_type: Mapped[str | None] = mapped_column(String(64))
    panel_name: Mapped[str | None] = mapped_column(String(128))
    callable_bases: Mapped[int | None] = mapped_column(BigInteger)
    reference_build: Mapped[str] = mapped_column(String(64))
    vcf_sample_name: Mapped[str | None] = mapped_column(String(128))
    normal_sample: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = created()


class SampleRelationship(Base):
    __tablename__ = "sample_relationships"
    id: Mapped[uuid.UUID] = pk()
    sample_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("samples.id", ondelete="CASCADE"), index=True)
    related_sample_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("samples.id", ondelete="CASCADE"))
    relationship_type: Mapped[str] = mapped_column(String(40), default="MATCHED_NORMAL")


class File(Base):
    __tablename__ = "files"
    id: Mapped[uuid.UUID] = pk()
    sample_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("samples.id"), index=True)
    original_filename: Mapped[str] = mapped_column(String(255))  # display only; never used as a path
    storage_key: Mapped[str] = mapped_column(String(255), unique=True)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    detected_format: Mapped[str] = mapped_column(String(16))
    validation_status: Mapped[str] = mapped_column(String(24), default="PENDING")
    validation_report: Mapped[dict | None] = mapped_column(JSONType)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = created()


class PipelineProfile(Base):
    __tablename__ = "pipeline_profiles"
    __table_args__ = (UniqueConstraint("name", "version", name="uq_profile_version"),)
    id: Mapped[uuid.UUID] = pk()
    name: Mapped[str] = mapped_column(String(120))
    version: Mapped[str] = mapped_column(String(32))
    config: Mapped[dict] = mapped_column(JSONType)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = created()


class ReferenceDataset(Base):
    __tablename__ = "reference_datasets"
    __table_args__ = (CheckConstraint(_in("kind", DATASET_KINDS), name="ck_dataset_kind"),)
    id: Mapped[uuid.UUID] = pk()
    name: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(24), index=True)
    assembly: Mapped[str | None] = mapped_column(String(64))
    version: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(24), default="AVAILABLE")
    license: Mapped[str | None] = mapped_column(String(200))
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    config: Mapped[dict] = mapped_column(JSONType)  # server-side only (paths); never returned by the API
    created_at: Mapped[datetime] = created()


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"
    __table_args__ = (CheckConstraint(_in("status", RUN_STATUSES), name="ck_run_status"), Index("ix_runs_status_created", "status", "created_at"))
    id: Mapped[uuid.UUID] = pk()
    sample_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("samples.id"), index=True)
    file_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("files.id"))
    profile_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pipeline_profiles.id"))
    reference_dataset_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("reference_datasets.id"))
    parent_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("analysis_runs.id"))
    status: Mapped[str] = mapped_column(String(16), default="QUEUED")
    current_stage: Mapped[str | None] = mapped_column(String(32))
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True)
    pipeline_version: Mapped[str | None] = mapped_column(String(32))
    rule_set_version: Mapped[str | None] = mapped_column(String(64))
    config_snapshot: Mapped[dict | None] = mapped_column(JSONType)
    config_snapshot_sha256: Mapped[str | None] = mapped_column(String(64))
    input_sha256: Mapped[str | None] = mapped_column(String(64))
    msi_import: Mapped[dict | None] = mapped_column(JSONType)
    summary: Mapped[dict | None] = mapped_column(JSONType)
    validation: Mapped[dict | None] = mapped_column(JSONType)
    sources: Mapped[list | None] = mapped_column(JSONType)
    limitations: Mapped[list | None] = mapped_column(JSONType)
    error: Mapped[dict | None] = mapped_column(JSONType)
    error_code: Mapped[str | None] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = created()
    started_at: Mapped[datetime | None] = mapped_column(TS)
    finished_at: Mapped[datetime | None] = mapped_column(TS)


class PipelineStage(Base):
    __tablename__ = "pipeline_stages"
    __table_args__ = (UniqueConstraint("analysis_run_id", "name", name="uq_stage_per_run"), CheckConstraint(_in("status", STAGE_STATUSES), name="ck_stage_status"))
    id: Mapped[uuid.UUID] = pk()
    analysis_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), default="PENDING")
    attempt: Mapped[int] = mapped_column(Integer, default=0)
    tool: Mapped[str | None] = mapped_column(String(120))
    tool_version: Mapped[str | None] = mapped_column(String(120))
    parameters: Mapped[dict | None] = mapped_column(JSONType)
    input_fingerprint: Mapped[str | None] = mapped_column(String(64))
    output_sha256: Mapped[str | None] = mapped_column(String(64))
    started_at: Mapped[str | None] = mapped_column(String(40))
    finished_at: Mapped[str | None] = mapped_column(String(40))
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    error: Mapped[dict | None] = mapped_column(JSONType)
    reused: Mapped[bool] = mapped_column(Boolean, default=False)


class Variant(Base):
    """Normalized variant identity, shared across runs (stable key = assembly:contig:pos:ref:alt)."""
    __tablename__ = "variants"
    id: Mapped[uuid.UUID] = pk()
    variant_key: Mapped[str] = mapped_column(String(600), unique=True, index=True)
    assembly: Mapped[str] = mapped_column(String(64))
    chrom: Mapped[str] = mapped_column(String(64))
    pos: Mapped[int] = mapped_column(Integer)
    ref: Mapped[str] = mapped_column(Text)
    alt: Mapped[str] = mapped_column(Text)
    variant_class: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = created()
    __table_args__ = (Index("ix_variants_locus", "assembly", "chrom", "pos"),)


class SampleVariant(Base):
    """A variant observed in a sample by one run. Carries technical metrics, assessment and a denormalized read model for listing."""
    __tablename__ = "sample_variants"
    __table_args__ = (UniqueConstraint("analysis_run_id", "variant_id", name="uq_run_variant"), CheckConstraint(_in("review_status", REVIEW_STATUSES), name="ck_sv_review"),
                      Index("ix_sv_level", "candidate_level"), Index("ix_sv_gene", "gene_symbol"), Index("ix_sv_review", "review_status"))
    id: Mapped[uuid.UUID] = pk()
    analysis_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), index=True)
    sample_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("samples.id"), index=True)
    variant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("variants.id"), index=True)
    vaf: Mapped[float | None] = mapped_column(Float)
    depth: Mapped[int | None] = mapped_column(Integer)
    ref_depth: Mapped[int | None] = mapped_column(Integer)
    alt_depth: Mapped[int | None] = mapped_column(Integer)
    qual: Mapped[float | None] = mapped_column(Float)
    genotype: Mapped[str | None] = mapped_column(String(32))
    filter_status: Mapped[str] = mapped_column(String(16))
    filter_reasons: Mapped[list] = mapped_column(JSONType)
    qc_notes: Mapped[list] = mapped_column(JSONType)
    normal: Mapped[dict | None] = mapped_column(JSONType)
    original: Mapped[dict] = mapped_column(JSONType)  # original VCF record fields (provenance)
    normalization_changed: Mapped[bool] = mapped_column(Boolean, default=False)
    candidate_level: Mapped[str] = mapped_column(String(32))
    points: Mapped[int] = mapped_column(Integer, default=0)
    tier_hint: Mapped[str | None] = mapped_column(String(16))
    assessment: Mapped[dict] = mapped_column(JSONType)
    cohort: Mapped[dict | None] = mapped_column(JSONType)
    review_status: Mapped[str] = mapped_column(String(24), default="PENDING_REVIEW")
    # denormalized read model (primary annotation + evidence digest)
    gene_symbol: Mapped[str | None] = mapped_column(String(64))
    hgvs_c: Mapped[str | None] = mapped_column(String(300))
    hgvs_p: Mapped[str | None] = mapped_column(String(300))
    consequence: Mapped[str | None] = mapped_column(String(300))
    impact: Mapped[str | None] = mapped_column(String(16))
    clinvar: Mapped[str | None] = mapped_column(String(120))
    gnomad_af: Mapped[float | None] = mapped_column(Float)
    evidence_count: Mapped[int] = mapped_column(Integer, default=0)


class VariantAnnotation(Base):
    __tablename__ = "variant_annotations"
    id: Mapped[uuid.UUID] = pk()
    sample_variant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sample_variants.id", ondelete="CASCADE"), index=True)
    gene_symbol: Mapped[str | None] = mapped_column(String(64), index=True)
    gene_id: Mapped[str | None] = mapped_column(String(64))
    transcript_id: Mapped[str | None] = mapped_column(String(64))
    biotype: Mapped[str | None] = mapped_column(String(64))
    canonical: Mapped[bool] = mapped_column(Boolean, default=False)
    consequence: Mapped[str] = mapped_column(String(300))
    impact: Mapped[str | None] = mapped_column(String(16))
    hgvs_c: Mapped[str | None] = mapped_column(String(300))
    hgvs_p: Mapped[str | None] = mapped_column(String(300))
    protein_position: Mapped[int | None] = mapped_column(Integer)
    exon: Mapped[str | None] = mapped_column(String(32))
    annotation_source: Mapped[str] = mapped_column(String(64))
    annotation_version: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSONType)


class EvidenceSource(Base):
    __tablename__ = "evidence_sources"
    __table_args__ = (UniqueConstraint("name", "release_version", "retrieved_at", "assembly", "status", name="uq_source_snapshot"),)
    id: Mapped[uuid.UUID] = pk()
    name: Mapped[str] = mapped_column(String(80), index=True)
    kind: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(24))
    release_version: Mapped[str | None] = mapped_column(String(80))
    retrieved_at: Mapped[str | None] = mapped_column(String(40))
    assembly: Mapped[str | None] = mapped_column(String(64))
    coverage: Mapped[str | None] = mapped_column(String(24))
    terms_url: Mapped[str | None] = mapped_column(String(300))
    reason: Mapped[str | None] = mapped_column(Text)
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    n_records: Mapped[int] = mapped_column(Integer, default=0)


class VariantEvidence(Base):
    __tablename__ = "variant_evidence"
    id: Mapped[uuid.UUID] = pk()
    sample_variant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sample_variants.id", ondelete="CASCADE"), index=True)
    evidence_source_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("evidence_sources.id"))
    source: Mapped[str] = mapped_column(String(80), index=True)
    source_record_id: Mapped[str | None] = mapped_column(String(200))
    source_url: Mapped[str | None] = mapped_column(String(500))
    evidence_category: Mapped[str] = mapped_column(String(48), index=True)
    evidence_type: Mapped[str | None] = mapped_column(String(48))
    disease_context: Mapped[str | None] = mapped_column(String(300))
    therapy: Mapped[str | None] = mapped_column(String(300))
    evidence_level: Mapped[str | None] = mapped_column(String(16))
    assertion: Mapped[str | None] = mapped_column(Text)
    direction: Mapped[str | None] = mapped_column(String(32))
    significance: Mapped[str | None] = mapped_column(String(80))
    statement: Mapped[str | None] = mapped_column(Text)
    review_status_src: Mapped[str | None] = mapped_column(String(120))
    review_stars: Mapped[int | None] = mapped_column(Integer)
    retrieved_at: Mapped[str | None] = mapped_column(String(40))
    source_release: Mapped[str | None] = mapped_column(String(80))
    parser_version: Mapped[str] = mapped_column(String(16))
    payload: Mapped[dict] = mapped_column(JSONType)


class BiomarkerResult(Base):
    __tablename__ = "biomarker_results"
    __table_args__ = (UniqueConstraint("analysis_run_id", "biomarker_type", name="uq_biomarker_per_run"),)
    id: Mapped[uuid.UUID] = pk()
    analysis_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), index=True)
    biomarker_type: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(24))
    value: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str | None] = mapped_column(String(40))
    method: Mapped[str] = mapped_column(String(120))
    method_version: Mapped[str] = mapped_column(String(80))
    reason: Mapped[str | None] = mapped_column(Text)
    parameters: Mapped[dict] = mapped_column(JSONType)
    limitations: Mapped[list] = mapped_column(JSONType)
    details: Mapped[dict] = mapped_column(JSONType)


class GeneDrugEvidence(Base):
    __tablename__ = "gene_drug_evidence"
    id: Mapped[uuid.UUID] = pk()
    analysis_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), index=True)
    gene_symbol: Mapped[str | None] = mapped_column(String(64), index=True)
    alteration: Mapped[str | None] = mapped_column(String(200))
    therapy: Mapped[str] = mapped_column(String(300))
    disease_context: Mapped[str | None] = mapped_column(String(300))
    evidence_level: Mapped[str | None] = mapped_column(String(16))
    direction: Mapped[str | None] = mapped_column(String(32))
    significance: Mapped[str | None] = mapped_column(String(80))
    source: Mapped[str] = mapped_column(String(80))
    source_record_id: Mapped[str | None] = mapped_column(String(200))
    source_url: Mapped[str | None] = mapped_column(String(500))
    retrieved_at: Mapped[str | None] = mapped_column(String(40))
    source_release: Mapped[str | None] = mapped_column(String(80))
    notice: Mapped[str] = mapped_column(String(300))


class CohortStudy(Base):
    __tablename__ = "cohort_studies"
    id: Mapped[uuid.UUID] = pk()
    study_code: Mapped[str] = mapped_column(String(120), unique=True)
    name: Mapped[str | None] = mapped_column(String(300))
    source: Mapped[str] = mapped_column(String(120))
    data_version: Mapped[str | None] = mapped_column(String(80))
    assembly: Mapped[str | None] = mapped_column(String(64))
    n_samples_profiled: Mapped[int] = mapped_column(Integer)
    citation: Mapped[str | None] = mapped_column(Text)
    terms_url: Mapped[str | None] = mapped_column(String(300))
    retrieved_at: Mapped[str | None] = mapped_column(String(40))
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)


class CohortObservation(Base):
    __tablename__ = "cohort_observations"
    id: Mapped[uuid.UUID] = pk()
    cohort_study_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cohort_studies.id", ondelete="CASCADE"), index=True)
    gene_symbol: Mapped[str] = mapped_column(String(64), index=True)
    protein_change: Mapped[str | None] = mapped_column(String(64))
    n_mutated: Mapped[int] = mapped_column(Integer)
    n_profiled: Mapped[int] = mapped_column(Integer)
    scope: Mapped[str] = mapped_column(String(16), default="gene")


class ReviewDecision(Base):
    """Append-only: the latest row per sample_variant is the current decision; earlier rows are history."""
    __tablename__ = "review_decisions"
    __table_args__ = (CheckConstraint(_in("review_status", REVIEW_STATUSES), name="ck_review_status"),)
    id: Mapped[uuid.UUID] = pk()
    sample_variant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sample_variants.id", ondelete="CASCADE"), index=True)
    review_status: Mapped[str] = mapped_column(String(24))
    classification: Mapped[str | None] = mapped_column(String(80))
    tier: Mapped[str | None] = mapped_column(String(16))
    rationale: Mapped[str] = mapped_column(Text)
    reviewed_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime] = created()


class ReviewNote(Base):
    __tablename__ = "review_notes"
    id: Mapped[uuid.UUID] = pk()
    sample_variant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sample_variants.id", ondelete="CASCADE"), index=True)
    note: Mapped[str] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = created()


class Report(Base):
    __tablename__ = "reports"
    id: Mapped[uuid.UUID] = pk()
    analysis_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), index=True)
    format: Mapped[str] = mapped_column(String(8))
    filename: Mapped[str] = mapped_column(String(160))
    storage_key: Mapped[str] = mapped_column(String(255), unique=True)
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = created()


class StoredBlob(Base):
    """Durable copy of stored files (uploads, run results, reports) for hosts whose local disk is ephemeral (e.g. Render free tier)."""
    __tablename__ = "stored_blobs"
    key: Mapped[str] = mapped_column(String(255), primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = created()


class AuditEvent(Base):
    """Append-only (database trigger blocks UPDATE/DELETE on PostgreSQL). Never stores genomic content."""
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    at: Mapped[datetime] = created()
    actor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    actor_label: Mapped[str] = mapped_column(String(320))
    action: Mapped[str] = mapped_column(String(80), index=True)
    entity_type: Mapped[str | None] = mapped_column(String(48))
    entity_id: Mapped[str | None] = mapped_column(String(64))
    detail: Mapped[dict | None] = mapped_column(JSONType)
    ip: Mapped[str | None] = mapped_column(String(64))
    request_id: Mapped[str | None] = mapped_column(String(64))
