"""Bootstrap and demo seeding.  python -m app.seed [--create-all] [--demo]

Credentials are NEVER hard-coded: pass ONCO_ADMIN_PASSWORD / ONCO_DEMO_PASSWORD or random ones are generated and printed once.
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.rbac import ROLES
from app.core.security import hash_password
from app.db import get_engine, session_factory
from app.models import AnalysisRun, Base, Case, CohortObservation, CohortStudy, File, PipelineProfile, Project, ProjectMember, ReferenceDataset, Role, Sample, User, UserRole
from app.services.runs import create_run, execute_run, storage
from pipeline.adapters.cohort import CohortProvider
from pipeline.workflows.config import load_profile

ASM = "SYNTHETIC-MINI-1"
REL = "SYNTHETIC-FIXTURE-1"
RET = "2026-01-01T00:00:00+00:00"
DEMO_EMAILS = ("analyst@example.org", "reviewer@example.org", "viewer@example.org")
DEMO_CASES = [  # (case code, sample code, vcf relative path, extra sample fields)
    ("CASE-DEMO-001", "SAMPLE-TUMOR-001", "vcf/tumor_only_001.vcf", {"vcf_sample_name": "SAMPLE-TUMOR-001", "callable_bases": None, "normal_sample": None}),
    ("CASE-DEMO-003", "SAMPLE-TUMOR-001", "vcf/invalid/ref_mismatch.vcf", {"vcf_sample_name": "SAMPLE-TUMOR-001", "callable_bases": None, "normal_sample": None}),
    ("CASE-DEMO-002", "SAMPLE-TUMOR-002", "vcf/tumor_normal_002.vcf", {"vcf_sample_name": "SAMPLE-TUMOR-002", "callable_bases": 1_000_000, "normal_sample": "SAMPLE-NORMAL-002"}),
]


def ensure_roles(db: Session) -> None:
    for r in ROLES:
        if db.get(Role, r) is None:
            db.add(Role(id=r, description=r))
    db.flush()


def ensure_user(db: Session, email: str, name: str, role: str, password: str, title: str | None = None) -> User:
    u = db.scalars(select(User).where(User.email == email.lower())).first()
    if u is None:
        u = User(email=email.lower(), full_name=name, title=title or role.capitalize(), password_hash=hash_password(password))
        db.add(u)
        db.flush()
        db.add(UserRole(user_id=u.id, role_id=role))
    return u


def ensure_profile(db: Session) -> PipelineProfile:
    cfg = load_profile("default-somatic-v1")
    p = db.scalars(select(PipelineProfile).where(PipelineProfile.name == cfg["name"], PipelineProfile.version == cfg["version"])).first()
    if p is None:
        p = PipelineProfile(name=cfg["name"], version=cfg["version"], config=cfg, is_active=True)
        db.add(p)
        db.flush()
    return p


def register_synthetic_datasets(db: Session, base: Path) -> None:
    def add(name: str, kind: str, config: dict) -> None:
        if db.scalars(select(ReferenceDataset).where(ReferenceDataset.name == name, ReferenceDataset.version == REL)).first() is None:
            db.add(ReferenceDataset(name=name, kind=kind, assembly=ASM, version=REL, status="AVAILABLE", license="CC0-1.0 (fictional data)", synthetic=True, config=config))

    meta = {"release_version": REL, "retrieved_at": RET, "coverage": "subset"}
    add("synthetic_mini.fa", "REFERENCE_GENOME", {"fasta": str(base / "reference" / "synthetic_mini.fa")})
    add("synthetic_genes.gff3", "GENE_MODEL", {"gff3": str(base / "annotation" / "synthetic_genes.gff3")})
    add("clinvar_synthetic.vcf", "EVIDENCE_SNAPSHOT", {"provider": "clinvar", "path": str(base / "evidence" / "clinvar_synthetic.vcf"), **meta})
    add("gnomad_synthetic.vcf", "EVIDENCE_SNAPSHOT", {"provider": "gnomad", "path": str(base / "evidence" / "gnomad_synthetic.vcf"), **meta})
    add("civic (synthetic)", "EVIDENCE_SNAPSHOT", {"provider": "civic", "variants": str(base / "evidence" / "civic_variants.tsv"), "evidence": str(base / "evidence" / "civic_evidence.tsv"), **meta})
    add("synthetic_demo_study", "COHORT", {"study_dir": str(base / "cohort" / "synthetic_demo_study"), "release_version": REL, "retrieved_at": RET})
    cohort = CohortProvider(base / "cohort" / "synthetic_demo_study", retrieved_at=RET, release_version=REL)
    if db.scalars(select(CohortStudy).where(CohortStudy.study_code == cohort.study_id)).first() is None:
        cs = CohortStudy(study_code=cohort.study_id or "synthetic_demo_study", name=cohort.study_name, source="cBioPortal-format (synthetic)", data_version=REL, assembly=cohort.build, n_samples_profiled=cohort.n_profiled,
                         retrieved_at=RET, synthetic=True)
        db.add(cs)
        db.flush()
        for gene, samples in cohort.gene.items():
            db.add(CohortObservation(cohort_study_id=cs.id, gene_symbol=gene, n_mutated=len(samples), n_profiled=cohort.n_profiled, scope="gene"))
    db.flush()


PANEL_ASM, PANEL_REL, PANEL_RET = "ONCO-DEMO-PANEL-1", "DEMO-PANEL-1.0", "2026-12-01T00:00:00+00:00"


def register_panel_datasets(db: Session, base: Path) -> None:
    """The generated demo panel (real gene symbols, generated genome): reference, gene model, ClinVar/gnomAD/CIViC-format snapshots and a fictional cohort."""
    if not (base / "reference" / "onco_demo_panel_1.fa").is_file():
        return

    def add(name: str, kind: str, config: dict) -> None:
        if db.scalars(select(ReferenceDataset).where(ReferenceDataset.name == name, ReferenceDataset.version == PANEL_REL)).first() is None:
            db.add(ReferenceDataset(name=name, kind=kind, assembly=PANEL_ASM, version=PANEL_REL, status="AVAILABLE", license="CC0-1.0 (generated data; illustrative records)", synthetic=True, config=config))

    meta = {"release_version": PANEL_REL, "retrieved_at": PANEL_RET, "coverage": "subset"}
    add("onco_demo_panel_1.fa", "REFERENCE_GENOME", {"fasta": str(base / "reference" / "onco_demo_panel_1.fa")})
    add("onco_demo_panel_genes.gff3", "GENE_MODEL", {"gff3": str(base / "annotation" / "onco_demo_panel_genes.gff3")})
    add("clinvar_demo_panel.vcf", "EVIDENCE_SNAPSHOT", {"provider": "clinvar", "path": str(base / "evidence" / "clinvar_demo_panel.vcf"), **meta})
    add("gnomad_demo_panel.vcf", "EVIDENCE_SNAPSHOT", {"provider": "gnomad", "path": str(base / "evidence" / "gnomad_demo_panel.vcf"), **meta})
    add("civic (demo panel)", "EVIDENCE_SNAPSHOT", {"provider": "civic", "variants": str(base / "evidence" / "civic_variants.tsv"), "evidence": str(base / "evidence" / "civic_evidence.tsv"), **meta})
    add("demo_panel_cohort", "COHORT", {"study_dir": str(base / "cohort" / "demo_panel_cohort"), "release_version": PANEL_REL, "retrieved_at": PANEL_RET})
    cohort = CohortProvider(base / "cohort" / "demo_panel_cohort", retrieved_at=PANEL_RET, release_version=PANEL_REL)
    if db.scalars(select(CohortStudy).where(CohortStudy.study_code == (cohort.study_id or "demo_panel_cohort"))).first() is None:
        cs = CohortStudy(study_code=cohort.study_id or "demo_panel_cohort", name=cohort.study_name, source="cBioPortal-format (generated, fictional)", data_version=PANEL_REL, assembly=cohort.build,
                         n_samples_profiled=cohort.n_profiled, retrieved_at=PANEL_RET, synthetic=True)
        db.add(cs)
        db.flush()
        for gene, samples in cohort.gene.items():
            db.add(CohortObservation(cohort_study_id=cs.id, gene_symbol=gene, n_mutated=len(samples), n_profiled=cohort.n_profiled, scope="gene"))
    db.flush()


def seed_demo(db: Session, admin: User, base: Path, run_inline: bool = True) -> list[str]:
    proj = db.scalars(select(Project).where(Project.name == "Demo Precision Oncology")).first()
    if proj is None:
        proj = Project(name="Demo Precision Oncology", description="Fictional data for software demonstration only.", created_by=admin.id)
        db.add(proj)
        db.flush()
    for u in db.scalars(select(User).where(User.email.in_([admin.email, *DEMO_EMAILS]))):  # self-registered users never get the demo project
        if db.get(ProjectMember, (proj.id, u.id)) is None:
            db.add(ProjectMember(project_id=proj.id, user_id=u.id, role="member"))
    st, profile = storage(), ensure_profile(db)
    run_ids: list[str] = []
    for ccode, scode, rel, extra in DEMO_CASES:
        case = db.scalars(select(Case).where(Case.project_id == proj.id, Case.case_code == ccode)).first()
        if case is not None:
            continue
        case = Case(project_id=proj.id, case_code=ccode, tumor_type="Synthetic carcinoma (demo)", disease_ontology_id="SYNTHETIC:0001", synthetic=True, created_by=admin.id)
        db.add(case)
        db.flush()
        sample = Sample(case_id=case.id, sample_code=scode, sample_type="TUMOR", assay_type="SYNTHETIC-PANEL", panel_name="synthetic-panel-v1", reference_build=ASM, **extra)
        db.add(sample)
        db.flush()
        key = st.new_key("uploads")
        data = (base / rel).read_bytes()
        sha, size = st.save_stream(key, [data], 10**9)
        st.persist(key)
        f = File(sample_id=sample.id, original_filename=Path(rel).name, storage_key=key, size_bytes=size, sha256=sha, detected_format="vcf", uploaded_by=admin.id)
        db.add(f)
        db.flush()
        ref = db.scalars(select(ReferenceDataset).where(ReferenceDataset.kind == "REFERENCE_GENOME")).first()
        run, _ = create_run(db, admin.id, sample, f, profile, ref)
        run_ids.append(str(run.id))
    db.commit()
    if run_inline:
        for rid in run_ids:
            execute_run(rid)
    return run_ids


def bootstrap(db: Session, demo: bool, creds: dict[str, str] | None = None) -> dict[str, str]:
    """Idempotent. Returns generated credentials (empty for users that already existed or were given explicit passwords)."""
    s, creds = get_settings(), creds or {}
    ensure_roles(db)
    out: dict[str, str] = {}

    def pw(label: str, env: str) -> str:
        v = os.environ.get(env) or creds.get(label) or secrets.token_urlsafe(18)
        if not os.environ.get(env) and label not in creds:
            out[label] = v
        return v

    admin_email = os.environ.get("ONCO_ADMIN_EMAIL", "admin@example.org")
    admin = ensure_user(db, admin_email, os.environ.get("ONCO_ADMIN_NAME", "Administrator"), "admin", pw("admin", "ONCO_ADMIN_PASSWORD"), "Administrator")
    ensure_profile(db)
    if os.environ.get("ONCO_RESET_ADMIN_PASSWORD") == "1":  # one-off recovery: set the variable, redeploy, then remove it
        admin.password_hash, admin.failed_logins, admin.locked_until, admin.is_active, admin.status = hash_password(pw("admin", "ONCO_ADMIN_PASSWORD")), 0, None, True, "ACTIVE"
    if demo:
        for email, name, role in [("analyst@example.org", "Demo Analyst", "analyst"), ("reviewer@example.org", "Demo Reviewer", "reviewer"), ("viewer@example.org", "Demo Viewer", "viewer")]:
            ensure_user(db, email, name, role, pw(role, "ONCO_DEMO_PASSWORD"))
        register_synthetic_datasets(db, s.datasets_dir)
        register_panel_datasets(db, s.datasets_dir.parent / "demo_panel")
    db.commit()
    if demo:
        seed_demo(db, admin, s.datasets_dir)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Bootstrap roles/admin/profile; optionally seed the synthetic demo")
    ap.add_argument("--create-all", action="store_true", help="create tables directly (SQLite dev only; production uses `alembic upgrade head`)")
    ap.add_argument("--demo", action="store_true", help="register synthetic datasets, demo users, and run the synthetic demo analyses")
    a = ap.parse_args()
    if a.create_all:
        Base.metadata.create_all(get_engine())
    with session_factory()() as db:
        creds = bootstrap(db, a.demo)
    if creds:
        print("Generated credentials (shown once; set ONCO_ADMIN_PASSWORD / ONCO_DEMO_PASSWORD to choose your own):", file=sys.stderr)
        for k, v in creds.items():
            print(f"  {k}: {v}", file=sys.stderr)
    print(json.dumps({"seeded": True, "demo": a.demo}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

_ = AnalysisRun
