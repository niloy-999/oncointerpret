"""Run creation and execution: DB entities -> pipeline config -> pipeline -> persisted result."""
from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import datetime, UTC
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.storage import LocalStorage, MirroredStorage
from app.db import session_factory
from app.models import AnalysisRun, Case, File, PipelineProfile, PipelineStage, ReferenceDataset, Sample
from app.services.persist import persist_result
from pipeline.schemas.models import EXECUTABLE_STAGES
from pipeline.workflows.runner import run_pipeline

log = logging.getLogger("oncointerpret.runs")


def storage() -> LocalStorage:
    s = get_settings()
    mirror = s.storage_backend == "db_mirror" or (s.storage_backend == "auto" and s.database_url.startswith("postgres"))
    return (MirroredStorage if mirror else LocalStorage)(s.storage_dir)


def _ensure_upload(db: Session, f: File) -> bool:
    """True when the uploaded VCF is on disk (restored from the database copy, or, for the bundled synthetic demo files, from the datasets folder)."""
    st = storage()
    if st.path(f.storage_key).is_file():
        return True
    for cand in get_settings().datasets_dir.parent.rglob(f.original_filename):
        if cand.is_file() and hashlib.sha256(cand.read_bytes()).hexdigest() == f.sha256:  # restored only when the content is byte-identical
            dest = st.path(f.storage_key)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(cand.read_bytes())
            st.persist(f.storage_key)
            return True
    return False


def ensure_result(db: Session, run: AnalysisRun) -> bool:
    """Make sure runs/<id>/result.json exists, rebuilding it deterministically from the stored input when the file was lost. False if it cannot be rebuilt."""
    st = storage()
    if st.path(f"runs/{run.id}/result.json").is_file():
        return True
    sample, f, profile = db.get(Sample, run.sample_id), db.get(File, run.file_id), db.get(PipelineProfile, run.profile_id)
    case = db.get(Case, sample.case_id) if sample else None
    ref = db.get(ReferenceDataset, run.reference_dataset_id) if run.reference_dataset_id else (latest_dataset(db, "REFERENCE_GENOME", sample.reference_build) if sample else None)
    if not (sample and case and f and profile and ref and _ensure_upload(db, f)):
        return False
    try:
        run_pipeline(build_config(db, run, sample, case, f, profile, ref))
    except Exception:  # noqa: BLE001
        log.exception("could not rebuild result for run %s", run.id)
        return False
    st.persist_tree(f"runs/{run.id}")
    return st.path(f"runs/{run.id}/result.json").is_file()


def latest_dataset(db: Session, kind: str, assembly: str | None = None, provider: str | None = None) -> ReferenceDataset | None:
    rows = db.scalars(select(ReferenceDataset).where(ReferenceDataset.kind == kind, ReferenceDataset.status == "AVAILABLE").order_by(ReferenceDataset.created_at.desc())).all()
    for r in rows:
        if assembly and r.assembly and r.assembly != assembly:
            continue
        if provider and r.config.get("provider") != provider:
            continue
        return r
    return None


def idempotency_key(sample_id: uuid.UUID, file_sha: str, profile_id: uuid.UUID, ref_id: uuid.UUID | None, msi: dict | None, client_key: str | None) -> str:
    if client_key:
        return f"c:{sample_id}:{client_key}"[:128]
    blob = json.dumps({"s": str(sample_id), "f": file_sha, "p": str(profile_id), "r": str(ref_id), "m": msi}, sort_keys=True)
    return "h:" + hashlib.sha256(blob.encode()).hexdigest()


def build_config(db: Session, run: AnalysisRun, sample: Sample, case: Case, file: File, profile: PipelineProfile, ref: ReferenceDataset) -> dict[str, Any]:
    st = storage()
    asm = ref.assembly or sample.reference_build
    cfg: dict[str, Any] = {
        "run_id": str(run.id), "vcf_path": str(st.path(file.storage_key)), "out_dir": str(st.path(f"runs/{run.id}")),
        "sample": {"sample_code": sample.sample_code, "sample_type": sample.sample_type, "assay_type": sample.assay_type, "panel_name": sample.panel_name, "callable_bases": sample.callable_bases,
                   "tumor_type": case.tumor_type, "disease_ontology_id": case.disease_ontology_id, "reference_build": sample.reference_build, "vcf_sample_name": sample.vcf_sample_name, "normal_sample": sample.normal_sample},
        "profile": {**profile.config, "name": profile.name, "version": profile.version},
        "reference": {"fasta": ref.config["fasta"], "build": asm}, "evidence": {},
    }
    gm = latest_dataset(db, "GENE_MODEL", asm)
    cfg["annotation"] = profile.config.get("annotation") or ({"engine": "genemodel", "gff3": gm.config["gff3"]} if gm else {"engine": "genemodel", "gff3": ""})
    for provider in ("clinvar", "gnomad", "civic"):
        ds = latest_dataset(db, "EVIDENCE_SNAPSHOT", asm, provider)
        if ds:
            c = {k: v for k, v in ds.config.items() if k != "provider"}
            c.setdefault("assembly", ds.assembly)
            cfg["evidence"][provider] = c
    co = latest_dataset(db, "COHORT", asm)
    if co:
        cfg["cohort"] = {k: v for k, v in co.config.items()}
    if run.msi_import:
        cfg["msi_import"] = run.msi_import
    return cfg


def create_run(db: Session, user_id: uuid.UUID | None, sample: Sample, file: File, profile: PipelineProfile, ref: ReferenceDataset | None, msi: dict | None = None,
               parent: AnalysisRun | None = None, client_key: str | None = None) -> tuple[AnalysisRun, bool]:
    key = idempotency_key(sample.id, file.sha256, profile.id, ref.id if ref else None, msi, client_key)
    existing = db.scalars(select(AnalysisRun).where(AnalysisRun.idempotency_key == key)).first()
    if existing is not None and existing.status != "FAILED":
        return existing, False
    if existing is not None:  # failed run with the same key: caller should use /retry; make a distinct key for a deliberate new run
        key = f"{key}:{uuid.uuid4().hex[:8]}"[:128]
    run = AnalysisRun(sample_id=sample.id, file_id=file.id, profile_id=profile.id, reference_dataset_id=ref.id if ref else None, parent_run_id=parent.id if parent else None,
                      status="QUEUED", idempotency_key=key, msi_import=msi, created_by=user_id, attempts=0)
    db.add(run)
    db.flush()
    for stage in EXECUTABLE_STAGES:
        db.add(PipelineStage(analysis_run_id=run.id, name=stage.value, status="PENDING", attempt=0))
    return run, True


def _mark_stage(run_id: uuid.UUID, stage: str, status: str) -> None:
    """Best-effort live progress in its own short transaction (visible to polling clients while the run executes)."""
    db = session_factory()()
    try:
        r = db.get(AnalysisRun, run_id)
        if r is not None:
            r.current_stage = stage if status == "RUNNING" else r.current_stage
            row = db.scalars(select(PipelineStage).where(PipelineStage.analysis_run_id == run_id, PipelineStage.name == stage)).first()
            if row is not None:
                row.status = status
            db.commit()
    finally:
        db.close()


def execute_run(run_id: str) -> None:
    """Entry point for the worker (RQ) or the inline thread pool. Never raises: failures are recorded on the run."""
    rid = uuid.UUID(run_id)
    db = session_factory()()
    try:
        run = db.get(AnalysisRun, rid)
        if run is None or run.status == "COMPLETED":
            return
        run.status, run.started_at, run.attempts = "RUNNING", datetime.now(UTC), (run.attempts or 0) + 1
        db.commit()
        sample, case = db.get(Sample, run.sample_id), None
        assert sample is not None  # noqa: S101
        case = db.get(Case, sample.case_id)
        file, profile = db.get(File, run.file_id), db.get(PipelineProfile, run.profile_id)
        ref = db.get(ReferenceDataset, run.reference_dataset_id) if run.reference_dataset_id else latest_dataset(db, "REFERENCE_GENOME", sample.reference_build)
        if not (case and file and profile and ref):
            raise RuntimeError("run is missing a required input (case/file/profile/reference)")
        cfg = build_config(db, run, sample, case, file, profile, ref)
        result = run_pipeline(cfg, resume=run.attempts > 1, on_stage=lambda s, st: _mark_stage(rid, s, st))
        run = db.get(AnalysisRun, rid)  # refresh after progress commits
        assert run is not None  # noqa: S101
        run.config_snapshot = result["config_snapshot"]
        persist_result(db, run, result)
        db.commit()
        storage().persist_tree(f"runs/{rid}")
    except Exception:  # noqa: BLE001
        log.exception("run %s crashed", run_id)
        db.rollback()
        run = db.get(AnalysisRun, rid)
        if run is not None:
            run.status, run.finished_at = "FAILED", datetime.now(UTC)
            run.error, run.error_code = {"code": "WORKER_ERROR", "message": "Unexpected worker error; see server logs"}, "WORKER_ERROR"
            db.commit()
    finally:
        db.close()
