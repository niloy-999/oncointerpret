"""Observable, resumable, idempotent pipeline orchestrator.

INGESTED -> VALIDATING -> NORMALIZING -> ANNOTATING -> EVIDENCE_AGGREGATION -> BIOMARKER_ANALYSIS -> PRIORITIZATION -> REPORTING -> COMPLETED|FAILED
Each stage is checkpointed to <out_dir>/stages/NN_<STAGE>.json with an input fingerprint; `resume=True` re-uses a stage only when its
fingerprint (config + input checksum + previous output) is unchanged, so retries are idempotent.
"""
from __future__ import annotations

import json
import time
from collections import Counter
from pathlib import Path
from typing import Any, Callable

from pipeline import PIPELINE_VERSION, RESEARCH_USE_NOTICE
from pipeline.adapters.bcftools import bcftools_normalized_keys, bcftools_version, compare_key_sets
from pipeline.adapters.evidence import PARSER_VERSION, aggregate_evidence, derive_gene_drug
from pipeline.adapters.vcf import validate_vcf
from pipeline.schemas.models import EXECUTABLE_STAGES, PipelineError, ReviewStatus, StageName, ValidationFailed
from pipeline.stages.annotate import AnnotatorUnavailable
from pipeline.stages.biomarkers import biomarker_results
from pipeline.stages.normalize import NORMALIZER_NAME, NORMALIZER_VERSION, normalize_vcf
from pipeline.stages.prioritize import RULESET_VERSION, prioritize
from pipeline.stages.report import LIMITATIONS, write_reports
from pipeline.utils import sha256_file, sha256_json, utcnow_iso
from pipeline.workflows.config import build_annotator, build_cohort, build_providers, build_reference, config_snapshot

LEVEL_ORDER = ["CANDIDATE_HIGH", "CANDIDATE", "INSUFFICIENT_EVIDENCE", "LOW_PRIORITY", "NOT_ASSESSED", "FILTERED_TECHNICAL"]


class Ctx:
    def __init__(self, cfg: dict[str, Any], state: dict[str, Any]):
        self.cfg, self.state = cfg, state
        self.sample = cfg["sample"]
        self.profile = cfg["profile"]
        self.out = Path(cfg["out_dir"])
        self._ref = None

    @property
    def ref(self):  # noqa: ANN201
        if self._ref is None:
            self._ref = build_reference(self.cfg)
        return self._ref


# --------------------------------------------------------------------------- stages (return: update, tool, version, params)
def st_ingest(c: Ctx):  # noqa: ANN201
    p = Path(c.cfg["vcf_path"])
    if not p.is_file():
        raise PipelineError("input VCF not found", code="INPUT_NOT_FOUND")
    return {"input": {"filename": p.name, "sha256": sha256_file(p), "size_bytes": p.stat().st_size}}, "oncointerpret-ingest", PIPELINE_VERSION, {"filename": p.name}


def st_validate(c: Ctx):  # noqa: ANN201
    rep = validate_vcf(c.cfg["vcf_path"], reference=c.ref, declared_build=c.sample.get("reference_build"), vcf_sample_name=c.sample.get("vcf_sample_name"))
    d = rep.to_dict()
    ns = c.sample.get("normal_sample")
    if ns and ns not in rep.samples:
        d["ok"], d["status"] = False, "INVALID"
        d["issues"].append({"code": "E_NORMAL_SAMPLE_NOT_FOUND", "severity": "ERROR", "message": f"matched normal sample {ns!r} not in VCF header", "line": None, "context": {}})
    c.state["validation"] = d
    if not d["ok"]:
        codes = sorted({i["code"] for i in d["issues"] if i["severity"] == "ERROR"})
        raise ValidationFailed("VCF validation failed: " + ", ".join(codes), details={"codes": codes})
    return {"validation": d}, "oncointerpret-vcf-validator", PIPELINE_VERSION, {"declared_build": c.sample.get("reference_build"), "reference_build": c.ref.build}


def st_normalize(c: Ctx):  # noqa: ANN201
    sel = c.state["validation"].get("selected_sample")
    out = normalize_vcf(c.cfg["vcf_path"], c.ref, vcf_sample_name=c.sample.get("vcf_sample_name") or sel, normal_sample_name=c.sample.get("normal_sample"), qc=c.profile.get("qc"))
    tool, ver = NORMALIZER_NAME, NORMALIZER_VERSION
    cross = None
    if c.profile.get("normalizer") == "bcftools":
        bkeys = bcftools_normalized_keys(c.cfg["vcf_path"], c.cfg["reference"]["fasta"], c.ref.build)
        cross = compare_key_sets({v["key"] for v in out["variants"]}, bkeys)
        if not cross["concordant"]:
            raise PipelineError("built-in normalizer and bcftools disagree", code="NORMALIZATION_DISCORDANT", details=cross)
        ver += f"+bcftools-{bcftools_version()}"
    return {"normalized": out}, tool, ver, {"assembly": c.ref.build, "qc": out["qc_config"], "bcftools_crosscheck": cross}


def st_annotate(c: Ctx):  # noqa: ANN201
    variants = c.state["normalized"]["variants"]
    ann = build_annotator(c.cfg, c.ref)
    try:
        res = ann.annotate_variants(variants) if c.cfg["annotation"]["engine"] == "genemodel" else ann.annotate_variants(variants, c.out / "work")
        available = True
    except AnnotatorUnavailable:
        if c.profile.get("annotation_on_unavailable") != "continue":
            raise
        res, available = {}, False
    d = ann.describe()
    return {"annotations": res, "annotation_available": available, "annotation_meta": d}, d["tool"], str(d.get("tool_version")), {k: v for k, v in d.items() if k not in {"tool", "tool_version"}}


def st_evidence(c: Ctx):  # noqa: ANN201
    variants = c.state["normalized"]["variants"]
    providers = build_providers({**c.cfg, "profile": c.profile}, c.ref)
    agg = aggregate_evidence(variants, providers, c.ref.build)
    cohort = build_cohort(c.cfg)
    ctx: dict[str, Any] = {}
    if cohort:
        for v in variants:
            a = (c.state["annotations"].get(v["key"]) or [None])[0]
            if a and a.get("gene_symbol"):
                r = cohort.lookup(a["gene_symbol"], a.get("hgvs_p"))
                if r and r["n_gene_mutated"]:
                    ctx[v["key"]] = r
    return ({"sources": agg["sources"], "evidence": agg["evidence"], "gene_drug": derive_gene_drug(agg["evidence"], c.state["annotations"]), "cohort": ctx, "cohort_source": cohort.info() if cohort else None},
            "oncointerpret-evidence", PARSER_VERSION, {"sources": [{"name": s["name"], "status": s["status"], "release": s["release_version"]} for s in agg["sources"]]})


def st_biomarkers(c: Ctx):  # noqa: ANN201
    s = {**c.sample, "normal_sample": c.sample.get("normal_sample")}
    res = biomarker_results(s, c.state["normalized"]["variants"], c.state["annotations"], c.state["evidence"], c.state["sources"], c.state["annotation_available"], c.profile.get("tmb_policy"), c.cfg.get("msi_import"))
    return {"biomarkers": res}, "oncointerpret-biomarkers", PIPELINE_VERSION, {"tmb_policy": c.profile.get("tmb_policy"), "msi_import_supplied": bool(c.cfg.get("msi_import"))}


def st_prioritize(c: Ctx):  # noqa: ANN201
    vs = c.state["normalized"]["variants"]
    a = prioritize(vs, c.state["annotations"], c.state["evidence"], c.sample, c.state["sources"], c.state["annotation_available"], c.profile.get("rules"))
    return {"assessments": a}, "oncointerpret-rules", RULESET_VERSION, {"rules": c.profile.get("rules")}


def assemble_variants(state: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for v in state["normalized"]["variants"]:
        k = v["key"]
        anns = state["annotations"].get(k, [])
        p = anns[0] if anns else {}
        recs = state["evidence"].get(k, [])
        cv = next((r for r in recs if r["source"] == "ClinVar"), None)
        gn = next((r for r in recs if r["source"] == "gnomAD"), None)
        a = state["assessments"][k]
        o = v["observation"]
        out.append({
            **{x: v[x] for x in ("key", "assembly", "chrom", "pos", "ref", "alt", "variant_class", "normalization_changed", "original")},
            "vaf": o["vaf"], "depth": o["depth"], "alt_depth": o["alt_depth"], "ref_depth": o["ref_depth"], "qual": o["qual"], "genotype": o["genotype"], "filter_status": o["filter_status"],
            "filter_reasons": o["filter_reasons"], "qc_notes": o["qc_notes"], "normal": o["normal"], "caller_filters": o["caller_filters"],
            "gene_symbol": p.get("gene_symbol"), "transcript_id": p.get("transcript_id"), "hgvs_c": p.get("hgvs_c"), "hgvs_p": p.get("hgvs_p"), "consequence": p.get("consequence"),
            "impact": p.get("impact"), "protein_position": p.get("protein_position"), "annotations": anns, "evidence": recs, "evidence_count": len(recs),
            "clinvar": cv["assertion"] if cv else None, "clinvar_review_stars": cv["review_stars"] if cv else None, "gnomad_af": gn["payload"].get("af") if gn else None,
            "assessment": a, "candidate_level": a["candidate_level"], "points": a["points"], "tier_hint": a["tier_hint"], "cohort": state.get("cohort", {}).get(k),
            "review_status": ReviewStatus.PENDING_REVIEW.value if a["candidate_level"] not in {"FILTERED_TECHNICAL", "NOT_ASSESSED"} else ReviewStatus.NOT_ASSESSED.value,
        })
    return out


def summarize(variants: list[dict[str, Any]], state: dict[str, Any]) -> dict[str, Any]:
    src_counts: Counter[str] = Counter()
    for v in variants:
        for s in {r["source"] for r in v["evidence"]}:
            src_counts[s] += 1
    top = sorted((v for v in variants if v["candidate_level"] in {"CANDIDATE_HIGH", "CANDIDATE"}), key=lambda v: (-v["points"], v["chrom"], v["pos"]))[:10]
    return {"n_variants": len(variants), "n_skipped": len(state["normalized"]["skipped"]), "by_filter_status": dict(Counter(v["filter_status"] for v in variants)),
            "by_candidate_level": dict(Counter(v["candidate_level"] for v in variants)), "by_consequence": dict(Counter((v["annotations"][0]["most_severe"] if v["annotations"] else "unannotated") for v in variants)),
            "variants_with_evidence_by_source": dict(src_counts), "n_with_any_evidence": sum(1 for v in variants if v["evidence_count"]), "n_annotated": sum(1 for v in variants if v["annotations"]),
            "top_candidate_keys": [v["key"] for v in top]}


def _result(cfg: dict[str, Any], state: dict[str, Any], records: list[dict[str, Any]], snap: dict[str, Any], snap_hash: str, status: str, started: str, finished: str | None, error: dict[str, Any] | None) -> dict[str, Any]:
    full = "assessments" in state
    variants = assemble_variants(state) if full else []
    ref = state.get("_ref_info") or {}
    return {
        "run_id": cfg["run_id"], "status": status, "pipeline_version": PIPELINE_VERSION, "rule_set_version": RULESET_VERSION, "notice": RESEARCH_USE_NOTICE, "started_at": started, "finished_at": finished,
        "sample": cfg["sample"], "reference": ref, "input": state.get("input"), "stages": records, "validation": state.get("validation"), "variants": variants,
        "summary": summarize(variants, state) if full else None, "biomarkers": state.get("biomarkers", []), "sources": state.get("sources", []) + ([state["cohort_source"]] if state.get("cohort_source") else []),
        "gene_drug": state.get("gene_drug", []), "skipped_alleles": (state.get("normalized") or {}).get("skipped", []), "annotation_meta": state.get("annotation_meta"),
        "config_snapshot": snap, "config_snapshot_sha256": snap_hash, "reports": state.get("reports", []), "error": error, "limitations": LIMITATIONS,
    }


def _notify(cb: Callable[[str, str], None] | None, stage: str, status: str) -> None:
    if cb:
        try:
            cb(stage, status)
        except Exception:  # progress reporting is best-effort
            pass


def run_fingerprint(cfg: dict[str, Any]) -> str:
    """Idempotency key: identical config + identical input bytes + same pipeline version."""
    return sha256_json({"snap": sha256_json(config_snapshot(cfg)), "vcf": sha256_file(cfg["vcf_path"]) if Path(cfg["vcf_path"]).is_file() else None, "v": PIPELINE_VERSION})


def run_pipeline(cfg: dict[str, Any], *, resume: bool = False, clock: Callable[[], str] = utcnow_iso, inject_failure: str | None = None,
                 on_stage: Callable[[str, str], None] | None = None) -> dict[str, Any]:
    """`on_stage(stage_name, status)` is called when a stage starts (RUNNING) and ends (SUCCEEDED/FAILED); callback errors never affect the run."""
    out = Path(cfg["out_dir"])
    (out / "stages").mkdir(parents=True, exist_ok=True)
    snap = config_snapshot(cfg)
    snap_hash = sha256_json(snap)
    vcf_sha = sha256_file(cfg["vcf_path"]) if Path(cfg["vcf_path"]).is_file() else "missing"
    ctx = Ctx(cfg, {})
    fns: dict[StageName, Callable[[Ctx], Any]] = {
        StageName.INGESTED: st_ingest, StageName.VALIDATING: st_validate, StageName.NORMALIZING: st_normalize, StageName.ANNOTATING: st_annotate,
        StageName.EVIDENCE_AGGREGATION: st_evidence, StageName.BIOMARKER_ANALYSIS: st_biomarkers, StageName.PRIORITIZATION: st_prioritize, StageName.REPORTING: None,
    }
    started = clock()
    records: list[dict[str, Any]] = []
    prev = "genesis"
    error: dict[str, Any] | None = None
    for idx, name in enumerate(EXECUTABLE_STAGES):
        if error:
            records.append({"name": name.value, "status": "PENDING", "attempt": 0, "tool": None, "tool_version": None, "parameters": {}, "started_at": None, "finished_at": None, "duration_seconds": None,
                            "input_fingerprint": None, "output_sha256": None, "error": None, "reused": False})
            continue
        ck = out / "stages" / f"{idx:02d}_{name.value}.json"
        fp = sha256_json({"snap": snap_hash, "vcf": vcf_sha, "prev": prev, "stage": name.value, "v": PIPELINE_VERSION})
        attempt = 1
        if ck.is_file():
            saved = json.loads(ck.read_text())
            attempt = saved["record"].get("attempt", 1) + 1
            if resume and saved["record"]["status"] == "SUCCEEDED" and saved["record"]["input_fingerprint"] == fp:
                ctx.state = saved["state"]
                rec = {**saved["record"], "reused": True}
                records.append(rec)
                prev = rec["output_sha256"]
                continue
        rec = {"name": name.value, "status": "RUNNING", "attempt": attempt, "tool": None, "tool_version": None, "parameters": {}, "started_at": clock(), "finished_at": None, "duration_seconds": None,
               "input_fingerprint": fp, "output_sha256": None, "error": None, "reused": False}
        t0 = time.monotonic()
        _notify(on_stage, name.value, "RUNNING")
        try:
            if inject_failure == name.value:
                raise PipelineError("injected failure for testing", code="INJECTED_FAILURE")
            if name == StageName.REPORTING:
                partial = _result(cfg, ctx.state, records, snap, snap_hash, "RUNNING", started, None, None)
                files = write_reports(partial, out / "reports")
                update, tool, ver, params = {"reports": files}, "oncointerpret-reports", PIPELINE_VERSION, {"formats": [f["format"] for f in files]}
            else:
                if name == StageName.INGESTED:
                    ctx.state["_ref_info"] = None
                update, tool, ver, params = fns[name](ctx)
            ctx.state.update(update)
            if name == StageName.VALIDATING:
                ref = ctx.ref
                ctx.state["_ref_info"] = {"build": ref.build, "fasta_name": ref.path.name, "fasta_sha256": sha256_file(ref.path), "n_contigs": len(ref.contigs)}
            rec.update(status="SUCCEEDED", tool=tool, tool_version=ver, parameters=params, output_sha256=sha256_json(update))
            prev = rec["output_sha256"]
        except PipelineError as e:
            rec.update(status="FAILED", error={"type": type(e).__name__, "code": e.code, "message": str(e)[:500], "details": {k: v for k, v in e.details.items() if k != "stderr_tail"}})
            error = rec["error"]
        except Exception as e:  # unexpected: do not leak internals/paths/genomic content
            rec.update(status="FAILED", error={"type": type(e).__name__, "code": "UNEXPECTED_ERROR", "message": "Unexpected error; see server logs", "details": {}})
            error = rec["error"]
        rec["finished_at"] = clock()
        rec["duration_seconds"] = round(time.monotonic() - t0, 4)
        _notify(on_stage, name.value, rec["status"])
        ck.write_text(json.dumps({"record": rec, "state": ctx.state}, default=str, sort_keys=True))
        records.append(rec)
    status = "FAILED" if error else "COMPLETED"
    result = _result(cfg, ctx.state, records, snap, snap_hash, status, started, clock(), error)
    (out / "result.json").write_text(json.dumps(result, indent=1, sort_keys=True, default=str))
    return result
