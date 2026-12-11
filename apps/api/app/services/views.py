"""Row -> JSON shaping. Shapes MUST match apps/web/lib/types.ts and docs/api-contracts.md (guarded by tests/test_contract.py)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.models import AnalysisRun, Case, PipelineProfile, Sample, SampleVariant, Variant
from app.services.metrics import duration_seconds


def aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)  # SQLite returns naive datetimes


def iso(dt: datetime | None) -> str | None:
    d = aware(dt)
    return d.astimezone(timezone.utc).replace(microsecond=0).isoformat() if d else None


def page(items: list[Any], total: int, p: int, size: int) -> dict[str, Any]:
    return {"items": items, "total": total, "page": p, "page_size": size}


def analysis_row(run: AnalysisRun, sample: Sample, case: Case, profile: PipelineProfile | None) -> dict[str, Any]:
    return {"id": str(run.id), "case_id": str(case.id), "case_code": case.case_code, "sample_id": str(sample.id), "sample_code": sample.sample_code, "sample_type": sample.sample_type,
            "status": run.status, "current_stage": run.current_stage, "created_at": iso(run.created_at), "started_at": iso(run.started_at), "finished_at": iso(run.finished_at),
            "duration_seconds": (round(d, 3) if (d := duration_seconds(aware(run.started_at), aware(run.finished_at))) is not None else None), "pipeline_version": run.pipeline_version or "",
            "profile_name": profile.name if profile else "", "reference_build": sample.reference_build, "n_variants": (run.summary or {}).get("n_variants"), "synthetic": bool(case.synthetic), "error_code": run.error_code}


def variant_row(sv: SampleVariant, v: Variant, run: AnalysisRun, sample: Sample, case: Case) -> dict[str, Any]:
    return {"id": str(sv.id), "analysis_id": str(run.id), "case_code": case.case_code, "sample_code": sample.sample_code, "key": v.variant_key, "chrom": v.chrom, "pos": v.pos, "ref": v.ref, "alt": v.alt,
            "variant_class": v.variant_class, "gene_symbol": sv.gene_symbol, "hgvs_c": sv.hgvs_c, "hgvs_p": sv.hgvs_p, "consequence": sv.consequence, "impact": sv.impact, "vaf": sv.vaf, "depth": sv.depth,
            "filter_status": sv.filter_status, "filter_reasons": sv.filter_reasons or [], "clinvar": sv.clinvar, "gnomad_af": sv.gnomad_af, "evidence_count": sv.evidence_count,
            "candidate_level": sv.candidate_level, "points": sv.points, "tier_hint": sv.tier_hint, "review_status": sv.review_status, "synthetic": bool(case.synthetic)}


def case_row(case: Case, project_name: str, n_samples: int, n_analyses: int) -> dict[str, Any]:
    return {"id": str(case.id), "project_id": str(case.project_id), "project_name": project_name, "case_code": case.case_code, "tumor_type": case.tumor_type, "disease_ontology_id": case.disease_ontology_id,
            "created_at": iso(case.created_at), "n_samples": n_samples, "n_analyses": n_analyses, "synthetic": bool(case.synthetic)}


def sample_row(s: Sample) -> dict[str, Any]:
    return {"id": str(s.id), "sample_code": s.sample_code, "sample_type": s.sample_type, "assay_type": s.assay_type, "panel_name": s.panel_name, "callable_bases": s.callable_bases,
            "reference_build": s.reference_build, "vcf_sample_name": s.vcf_sample_name, "normal_sample": s.normal_sample}
