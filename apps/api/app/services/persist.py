"""Persist a pipeline result dict into the relational model (idempotent per run: re-persisting replaces derived rows)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import (AnalysisRun, BiomarkerResult, EvidenceSource, GeneDrugEvidence, PipelineStage, ReviewDecision, SampleVariant, Variant, VariantAnnotation, VariantEvidence)

CHUNK = 500


def _source_ids(db: Session, sources: list[dict[str, Any]]) -> dict[str, uuid.UUID]:
    out: dict[str, uuid.UUID] = {}
    for s in sources:
        q = select(EvidenceSource).where(EvidenceSource.name == s["name"], EvidenceSource.release_version == s.get("release_version"), EvidenceSource.retrieved_at == s.get("retrieved_at"),
                                         EvidenceSource.assembly == s.get("assembly"), EvidenceSource.status == s["status"])
        row = db.scalars(q).first()
        if row is None:
            row = EvidenceSource(name=s["name"], kind=s.get("kind", "variant"), status=s["status"], release_version=s.get("release_version"), retrieved_at=s.get("retrieved_at"), assembly=s.get("assembly"),
                                 coverage=s.get("coverage"), terms_url=s.get("terms_url"), reason=s.get("reason"), synthetic=bool(s.get("synthetic")), n_records=int(s.get("n_records") or 0))
            db.add(row)
            db.flush()
        out[s["name"]] = row.id
    return out


def persist_stages(db: Session, run: AnalysisRun, stages: list[dict[str, Any]]) -> None:
    existing = {s.name: s for s in db.scalars(select(PipelineStage).where(PipelineStage.analysis_run_id == run.id))}
    for st in stages:
        row = existing.get(st["name"]) or PipelineStage(analysis_run_id=run.id, name=st["name"])
        row.status, row.attempt, row.tool, row.tool_version = st["status"], st.get("attempt", 0), st.get("tool"), st.get("tool_version")
        row.parameters, row.input_fingerprint, row.output_sha256 = st.get("parameters"), st.get("input_fingerprint"), st.get("output_sha256")
        row.started_at, row.finished_at, row.duration_seconds = st.get("started_at"), st.get("finished_at"), st.get("duration_seconds")
        row.error, row.reused = st.get("error"), bool(st.get("reused"))
        db.add(row)


def persist_result(db: Session, run: AnalysisRun, result: dict[str, Any]) -> None:
    persist_stages(db, run, result["stages"])
    run.validation = result.get("validation")
    run.sources = result.get("sources")
    run.limitations = result.get("limitations")
    run.pipeline_version, run.rule_set_version = result["pipeline_version"], result["rule_set_version"]
    run.config_snapshot_sha256 = result["config_snapshot_sha256"]
    run.input_sha256 = (result.get("input") or {}).get("sha256")
    run.summary = result.get("summary")
    run.error = result.get("error")
    run.error_code = (result.get("error") or {}).get("code")
    run.current_stage = next((s["name"] for s in result["stages"] if s["status"] == "FAILED"), "COMPLETED" if result["status"] == "COMPLETED" else run.current_stage)
    # replace derived rows (idempotent re-persist) -- but never destroy reviewer decisions
    n_reviews = db.scalar(select(func.count()).select_from(ReviewDecision).join(SampleVariant, ReviewDecision.sample_variant_id == SampleVariant.id).where(SampleVariant.analysis_run_id == run.id)) or 0
    if n_reviews:
        raise RuntimeError("run has reviewer decisions and is immutable")
    db.execute(delete(SampleVariant).where(SampleVariant.analysis_run_id == run.id))
    db.execute(delete(BiomarkerResult).where(BiomarkerResult.analysis_run_id == run.id))
    db.execute(delete(GeneDrugEvidence).where(GeneDrugEvidence.analysis_run_id == run.id))
    db.flush()
    if result["status"] == "COMPLETED":
        src_ids = _source_ids(db, result["sources"])
        keys = [v["key"] for v in result["variants"]]
        known: dict[str, uuid.UUID] = {}
        for i in range(0, len(keys), CHUNK):
            for vid, k in db.execute(select(Variant.id, Variant.variant_key).where(Variant.variant_key.in_(keys[i:i + CHUNK]))):
                known[k] = vid
        for v in result["variants"]:
            if v["key"] not in known:
                row = Variant(variant_key=v["key"], assembly=v["assembly"], chrom=v["chrom"], pos=v["pos"], ref=v["ref"], alt=v["alt"], variant_class=v["variant_class"])
                db.add(row)
                db.flush()
                known[v["key"]] = row.id
            a = v["assessment"]
            sv = SampleVariant(
                analysis_run_id=run.id, sample_id=run.sample_id, variant_id=known[v["key"]], vaf=v["vaf"], depth=v["depth"], ref_depth=v["ref_depth"], alt_depth=v["alt_depth"], qual=v["qual"], genotype=v["genotype"],
                filter_status=v["filter_status"], filter_reasons=v["filter_reasons"], qc_notes=v["qc_notes"], normal=v["normal"], original=v["original"], normalization_changed=bool(v["normalization_changed"]),
                candidate_level=v["candidate_level"], points=v["points"], tier_hint=v["tier_hint"], assessment=a, cohort=v["cohort"], review_status=v["review_status"], gene_symbol=v["gene_symbol"],
                hgvs_c=v["hgvs_c"], hgvs_p=v["hgvs_p"], consequence=v["consequence"], impact=v["impact"], clinvar=v["clinvar"], gnomad_af=v["gnomad_af"], evidence_count=v["evidence_count"])
            db.add(sv)
            db.flush()
            for an in v["annotations"]:
                db.add(VariantAnnotation(sample_variant_id=sv.id, gene_symbol=an.get("gene_symbol"), gene_id=an.get("gene_id"), transcript_id=an.get("transcript_id"), biotype=an.get("biotype"),
                                         canonical=bool(an.get("canonical")), consequence=an["consequence"], impact=an.get("impact"), hgvs_c=an.get("hgvs_c"), hgvs_p=an.get("hgvs_p"),
                                         protein_position=an.get("protein_position"), exon=an.get("exon") or an.get("intron"), annotation_source=an["annotation_source"], annotation_version=an["annotation_version"], payload=an))
            for e in v["evidence"]:
                db.add(VariantEvidence(sample_variant_id=sv.id, evidence_source_id=src_ids.get(e["source"]), source=e["source"], source_record_id=e.get("source_record_id"), source_url=e.get("source_url"),
                                       evidence_category=e["evidence_category"], evidence_type=e.get("evidence_type"), disease_context=e.get("disease_context"), therapy=e.get("therapy"),
                                       evidence_level=e.get("evidence_level"), assertion=e.get("assertion"), direction=e.get("direction"), significance=e.get("significance"), statement=e.get("statement"),
                                       review_status_src=e.get("review_status"), review_stars=e.get("review_stars"), retrieved_at=e.get("retrieved_at"), source_release=e.get("source_release"),
                                       parser_version=e["parser_version"], payload=e.get("payload") or {}))
        for b in result["biomarkers"]:
            db.add(BiomarkerResult(analysis_run_id=run.id, biomarker_type=b["biomarker_type"], status=b["status"], value=b["value"], unit=b["unit"], method=b["method"], method_version=b["method_version"],
                                   reason=b["reason"], parameters=b["parameters"], limitations=b["limitations"], details=b["details"]))
        for g in result["gene_drug"]:
            db.add(GeneDrugEvidence(analysis_run_id=run.id, gene_symbol=g["gene_symbol"], alteration=g["alteration"], therapy=g["therapy"], disease_context=g["disease_context"], evidence_level=g["evidence_level"],
                                    direction=g["direction"], significance=g["significance"], source=g["source"], source_record_id=g["source_record_id"], source_url=g["source_url"],
                                    retrieved_at=g["retrieved_at"], source_release=g["source_release"], notice=g["notice"]))
    run.status = result["status"]
    run.finished_at = datetime.now(timezone.utc)
