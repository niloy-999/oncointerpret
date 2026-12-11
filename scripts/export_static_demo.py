#!/usr/bin/env python3
"""Export static demo JSON for the web UI from REAL pipeline runs on the SYNTHETIC dataset.

Output mirrors the API contract (docs/api-contracts.md) so `NEXT_PUBLIC_DEMO_MODE=static` can run the UI with no backend.
Usage: python scripts/export_static_demo.py [--out apps/web/public/demo-data]
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline import PIPELINE_VERSION, RESEARCH_USE_NOTICE  # noqa: E402
from pipeline.cli import DEMO_SAMPLES, SYN, synthetic_config  # noqa: E402
from pipeline.workflows.runner import run_pipeline  # noqa: E402

NS = uuid.UUID("6f1c0c1e-0d3a-5b7e-9a55-0a0c0e1a0001")
uid = lambda *p: str(uuid.uuid5(NS, "/".join(p)))  # noqa: E731
PROJECT_ID = uid("project", "synthetic-demo")
ORG_NAME, ORG_TAG = "Demo Organization", "Research workspace (synthetic demo)"
SOURCES_CONFIGURED = ["ClinVar", "gnomAD", "CIViC", "COSMIC", "OncoKB", "cBioPortal-format cohort"]


def jdump(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=1, sort_keys=True, default=str))


def page(items):
    return {"items": items, "total": len(items), "page": 1, "page_size": max(25, len(items))}


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def analysis_row(a: dict) -> dict:
    return {k: a[k] for k in ("id", "case_id", "case_code", "sample_id", "sample_code", "sample_type", "status", "current_stage", "created_at", "started_at", "finished_at", "duration_seconds",
                              "pipeline_version", "profile_name", "reference_build", "n_variants", "synthetic", "error_code")}


def variant_row(a: dict, v: dict) -> dict:
    return {"id": uid("variant", a["id"], v["key"]), "analysis_id": a["id"], "case_code": a["case_code"], "sample_code": a["sample_code"], "key": v["key"], "chrom": v["chrom"], "pos": v["pos"],
            "ref": v["ref"], "alt": v["alt"], "variant_class": v["variant_class"], "gene_symbol": v["gene_symbol"], "hgvs_c": v["hgvs_c"], "hgvs_p": v["hgvs_p"], "consequence": v["consequence"],
            "impact": v["impact"], "vaf": v["vaf"], "depth": v["depth"], "filter_status": v["filter_status"], "filter_reasons": v["filter_reasons"], "clinvar": v["clinvar"], "gnomad_af": v["gnomad_af"],
            "evidence_count": v["evidence_count"], "candidate_level": v["candidate_level"], "points": v["points"], "tier_hint": v["tier_hint"], "review_status": v["review_status"], "synthetic": a["synthetic"]}


def variant_detail(a: dict, v: dict) -> dict:
    d = variant_row(a, v)
    d.update(assembly=v["assembly"], original=v["original"], normalization_changed=v["normalization_changed"], ref_depth=v["ref_depth"], alt_depth=v["alt_depth"], qual=v["qual"], genotype=v["genotype"],
             qc_notes=v["qc_notes"], normal=v["normal"], annotations=v["annotations"], evidence=v["evidence"], cohort=v["cohort"], reviews=[], notes=[],
             assessment={k: v["assessment"][k] for k in ("reasons", "rule_set_version", "tier_hint_basis", "notice", "evidence_state", "population_class")})
    return d


def top_candidate(a: dict, v: dict) -> dict:
    recs = v["evidence"]
    cv = next((r for r in recs if r["source"] == "ClinVar"), None)
    civ = [r for r in recs if r["source"] == "CIViC"]
    gn = next((r for r in recs if r["source"] == "gnomAD"), None)
    ther = [r for r in civ if r["evidence_category"] == "THERAPEUTIC_ASSOCIATION"]
    levels = sorted({r["evidence_level"] for r in ther if r["evidence_level"]})
    return {"sample_variant_id": uid("variant", a["id"], v["key"]), "analysis_id": a["id"], "gene_symbol": v["gene_symbol"], "hgvs_c": v["hgvs_c"], "hgvs_p": v["hgvs_p"], "consequence": v["consequence"],
            "candidate_level": v["candidate_level"], "tier_hint": v["tier_hint"], "points": v["points"], "review_status": v["review_status"],
            "evidence": {"clinvar": {"assertion": cv["assertion"], "review_status": cv["review_status"], "id": cv["source_record_id"]} if cv else None,
                         "civic": {"n": len(civ), "best_level": min((r["evidence_level"] for r in civ if r["evidence_level"]), default=None), "disease_matched": bool(v["assessment"].get("disease_match"))} if civ else None,
                         "gnomad": {"af": gn["payload"].get("af")} if gn else None},
            "therapeutic": {"n_records": len(ther), "levels": levels, "therapies": sorted({r["therapy"] for r in ther if r["therapy"]}), "disease_matched": bool(v["assessment"].get("disease_match"))},
            "reasons": v["assessment"]["reasons"], "synthetic": a["synthetic"], "notice": v["assessment"]["notice"]}


def main(out: Path) -> None:
    now = datetime.now(timezone.utc).replace(microsecond=0)
    tmp = Path(tempfile.mkdtemp())
    plan = [("SAMPLE-TUMOR-001", "CASE-DEMO-001", "tumor_only_001.vcf", False), ("SAMPLE-TUMOR-001", "CASE-DEMO-003", "invalid/ref_mismatch.vcf", True), ("SAMPLE-TUMOR-002", "CASE-DEMO-002", "tumor_normal_002.vcf", False)]
    analyses: list[dict] = []
    results: dict[str, dict] = {}
    for i, (scode, ccode, vcf, _bad) in enumerate(plan):
        s = {k: v for k, v in DEMO_SAMPLES[scode].items() if k != "vcf"}
        run_id = uid("analysis", ccode)
        res = run_pipeline(synthetic_config(SYN / "vcf" / vcf, s, tmp / ccode, run_id=run_id))
        created = now - timedelta(seconds=(len(plan) - i) * 90)
        started = created + timedelta(seconds=2)
        finished = started + timedelta(seconds=sum(st["duration_seconds"] or 0 for st in res["stages"]))
        a = {"id": run_id, "case_id": uid("case", ccode), "case_code": ccode, "sample_id": uid("sample", ccode, scode), "sample_code": scode, "sample_type": s["sample_type"], "status": res["status"],
             "current_stage": next((st["name"] for st in res["stages"] if st["status"] == "FAILED"), "COMPLETED"), "created_at": iso(created), "started_at": iso(started), "finished_at": iso(finished),
             "duration_seconds": round((finished - started).total_seconds(), 3), "pipeline_version": PIPELINE_VERSION, "profile_name": "default-somatic-v1", "reference_build": res["sample"]["reference_build"],
             "n_variants": res["summary"]["n_variants"] if res["summary"] else None, "synthetic": True, "error_code": (res["error"] or {}).get("code"), "sample": s}
        analyses.append(a)
        results[run_id] = res
    if out.exists():
        for child in out.iterdir():
            shutil.rmtree(child) if child.is_dir() else child.unlink()
    done = [a for a in analyses if a["status"] == "COMPLETED"]
    latest = max(done, key=lambda a: a["finished_at"])
    lres = results[latest["id"]]

    # ------------------------------------------------------------------ core resources
    jdump(out / "system/info.json", {"app_name": "OncoInterpret", "version": PIPELINE_VERSION, "org_name": ORG_NAME, "org_tagline": ORG_TAG, "environment": "static-demo", "research_use_notice": RESEARCH_USE_NOTICE, "db": "ok", "queue": "static", "synthetic_mode": True, "time": iso(now)})
    jdump(out / "auth/me.json", {"id": uid("user", "demo"), "email": "demo@example.org", "full_name": "Demo Analyst", "title": "Bioinformatician", "roles": ["admin"], "permissions": ["*"], "is_active": True})
    projects = [{"id": PROJECT_ID, "name": "Demo Precision Oncology", "description": "Fictional data for software demonstration only.", "created_at": iso(now - timedelta(minutes=10)), "n_cases": 3, "role": "admin"}]
    jdump(out / "projects.json", page(projects))
    cases, case_detail = [], {}
    for a in analyses:
        c = {"id": a["case_id"], "project_id": PROJECT_ID, "project_name": projects[0]["name"], "case_code": a["case_code"], "tumor_type": a["sample"]["tumor_type"], "disease_ontology_id": a["sample"]["disease_ontology_id"],
             "created_at": a["created_at"], "n_samples": 1, "n_analyses": 1, "synthetic": True}
        cases.append(c)
        sm = a["sample"]
        samples = [{"id": a["sample_id"], "sample_code": a["sample_code"], "sample_type": sm["sample_type"], "assay_type": sm["assay_type"], "panel_name": sm["panel_name"], "callable_bases": sm["callable_bases"], "reference_build": sm["reference_build"],
                    "vcf_sample_name": sm["vcf_sample_name"], "normal_sample": sm["normal_sample"]}]
        case_detail[a["case_id"]] = {**c, "samples": samples, "analyses": [analysis_row(a)]}
    jdump(out / "cases.json", page(cases))
    for cid, d in case_detail.items():
        jdump(out / f"cases/{cid}.json", d)
    jdump(out / "analyses.json", page(sorted([analysis_row(a) for a in analyses], key=lambda r: r["created_at"], reverse=True)))
    all_variants: list[dict] = []
    ev_rows: dict[str, dict] = {}
    for a in analyses:
        res = results[a["id"]]
        detail = {**analysis_row(a), "stages": [{k: st[k] for k in ("name", "status", "attempt", "tool", "tool_version", "started_at", "finished_at", "duration_seconds", "error", "reused")} for st in res["stages"]],
                  "validation": ({"status": res["validation"]["status"], "n_records": res["validation"]["n_records"], "issues": [{k: i[k] for k in ("code", "severity", "message", "line")} for i in res["validation"]["issues"]]} if res["validation"] else None),
                  "summary": res["summary"], "sources": res["sources"], "config_snapshot_sha256": res["config_snapshot_sha256"], "input": res["input"], "error": ({"code": res["error"]["code"], "message": res["error"]["message"]} if res["error"] else None), "limitations": res["limitations"]}
        jdump(out / f"analyses/{a['id']}.json", detail)
        rows = [variant_row(a, v) for v in res["variants"]]
        jdump(out / f"analyses/{a['id']}/variants.json", page(rows))
        jdump(out / f"analyses/{a['id']}/biomarkers.json", page(res["biomarkers"]))
        all_variants += rows
        for v in res["variants"]:
            jdump(out / f"variants/{uid('variant', a['id'], v['key'])}.json", variant_detail(a, v))
            for r in v["evidence"]:
                k = uid("evidence", a["id"], v["key"], r["source"], str(r["source_record_id"]))
                ev_rows[k] = {"id": k, "source": r["source"], "source_record_id": r["source_record_id"], "source_url": r["source_url"], "gene_symbol": v["gene_symbol"], "variant": v["hgvs_c"] or v["key"], "hgvs_p": v["hgvs_p"],
                              "evidence_category": r["evidence_category"], "evidence_level": r["evidence_level"], "disease_context": r["disease_context"], "therapy": r["therapy"], "assertion": r["assertion"], "direction": r["direction"],
                              "source_release": r["source_release"], "retrieved_at": r["retrieved_at"], "case_code": a["case_code"], "synthetic": a["synthetic"]}
    jdump(out / "variants.json", page(all_variants))
    jdump(out / "evidence.json", page(list(ev_rows.values())))
    srcs = [{**s, "n_records": s.get("n_records", 0)} for s in lres["sources"]]
    jdump(out / "evidence/sources.json", page([{k: s.get(k) for k in ("name", "kind", "status", "reason", "release_version", "retrieved_at", "assembly", "coverage", "terms_url", "n_records", "synthetic")} for s in srcs]))
    # ------------------------------------------------------------------ report + dashboard
    rep_id = uid("report", latest["id"], "pdf")
    pdf = next(f for f in lres["reports"] if f["format"] == "pdf")
    reports = [{"id": uid("report", latest["id"], f["format"]), "analysis_id": latest["id"], "case_code": latest["case_code"], "sample_code": latest["sample_code"], "format": f["format"], "filename": f["filename"], "sha256": f["sha256"],
                "size_bytes": f["size_bytes"], "created_at": latest["finished_at"], "created_by": "Demo Analyst"} for f in lres["reports"]]
    jdump(out / "reports.json", page(reports))
    stage = {s["name"]: s["status"] for s in lres["stages"]}
    sections = [{"label": "Variant annotation", "included": stage["ANNOTATING"] == "SUCCEEDED"}, {"label": "Biomarker analysis", "included": stage["BIOMARKER_ANALYSIS"] == "SUCCEEDED"},
                {"label": "Gene–drug evidence", "included": stage["EVIDENCE_AGGREGATION"] == "SUCCEEDED"}, {"label": "Provenance and limitations", "included": True}]
    days = 30
    labels = [(now - timedelta(days=days - 1 - i)).date().isoformat() for i in range(days)]
    per_day, ok_day = Counter(a["created_at"][:10] for a in analyses), Counter(a["created_at"][:10] for a in done)
    n_done, n_failed = len(done), len(analyses) - len(done)
    cfg_status = {s["name"]: s for s in lres["sources"]}
    items = [{"name": n, "status": cfg_status[n]["status"] if n in cfg_status else "UNAVAILABLE", "synthetic": bool(cfg_status.get(n, {}).get("synthetic")), "reason": cfg_status.get(n, {}).get("reason")} for n in SOURCES_CONFIGURED]
    gene_runs: Counter = Counter()
    for a in done:
        for g in {v["gene_symbol"] for v in results[a["id"]]["variants"] if v["gene_symbol"] and v["filter_status"] == "PASS" and v["impact"] in {"HIGH", "MODERATE"}}:
            gene_runs[g] += 1
    top_genes = [{"gene": g, "n_analyses": n, "pct": round(100 * n / n_done, 1)} for g, n in gene_runs.most_common(3)]
    best = max((v for v in lres["variants"] if v["candidate_level"] in {"CANDIDATE_HIGH", "CANDIDATE"}), key=lambda v: v["points"], default=None)
    failed = [a for a in analyses if a["status"] == "FAILED"]
    alerts = [{"level": "error", "message": f"Analysis for {a['case_code']} failed at {a['current_stage']} ({a['error_code']}).", "href": f"/analyses/{a['id']}"} for a in failed]
    alerts += [{"level": "info", "message": f"{s['name']} requires a licence and is not queried.", "href": "/evidence"} for s in items if s["status"] == "LICENSE_REQUIRED"]
    alerts.append({"level": "info", "message": "Showing synthetic demonstration data only.", "href": None})
    summary = {
        "generated_at": iso(now), "window_days": days, "scope": "static demo (all synthetic)",
        "totals": {"analyses": {"value": len(analyses), "previous": 0, "delta_pct": None},
                   "success_rate": {"value": round(100 * n_done / (n_done + n_failed), 1), "completed": n_done, "failed": n_failed, "denominator": n_done + n_failed, "previous": None, "delta_pts": None},
                   "avg_runtime_seconds": {"value": round(sum(a["duration_seconds"] for a in done) / n_done, 3), "n": n_done, "previous": None, "delta_pct": None},
                   "sources": {"available": sum(1 for s in items if s["status"] in {"AVAILABLE", "STALE"}), "configured": len(items), "items": items}},
        "series": {"labels": labels, "analyses": [per_day.get(d, 0) for d in labels], "successful": [ok_day.get(d, 0) for d in labels]},
        "latest_analysis": {"id": latest["id"], "case_code": latest["case_code"], "sample_code": latest["sample_code"], "status": latest["status"], "finished_at": latest["finished_at"], "tumor_type": latest["sample"]["tumor_type"], "synthetic": True},
        "biomarkers": {"analysis_id": latest["id"], "case_code": latest["case_code"], "items": lres["biomarkers"]},
        "top_genes": {"denominator": n_done, "scope": f"Share of {n_done} completed analyses with a passing protein-altering variant in the gene.", "items": top_genes},
        "top_candidate": top_candidate(latest, best) if best else None,
        "latest_report": {"id": rep_id, "analysis_id": latest["id"], "filename": pdf["filename"], "format": "pdf", "created_at": latest["finished_at"], "sections": sections},
        "alerts": alerts, "counts": {"pending_review": sum(1 for v in all_variants if v["review_status"] == "PENDING_REVIEW"), "failed_runs": n_failed},
    }
    jdump(out / "dashboard/summary.json", summary)
    # ------------------------------------------------------------------ admin + search
    roles = [("Demo Analyst", "admin"), ("Demo Reviewer", "reviewer"), ("Demo Viewer", "viewer"), ("Demo Pipeline Analyst", "analyst")]
    jdump(out / "admin/users.json", page([{"id": uid("user", n), "email": n.lower().replace(" ", ".") + "@example.org", "full_name": n, "roles": [r], "is_active": True, "last_login_at": None} for n, r in roles]))
    jdump(out / "pipeline-profiles.json", page([{"id": uid("profile", "default"), "name": "default-somatic-v1", "version": "1.0.0", "is_active": True, "config": lres["config_snapshot"].get("profile", {})}]))
    man = (SYN / "manifest.yaml").read_text()
    jdump(out / "reference-datasets.json", page([{"id": uid("ref", n), "name": n, "kind": k, "assembly": "SYNTHETIC-MINI-1", "version": "SYNTHETIC-FIXTURE-1", "status": "AVAILABLE", "synthetic": True, "license": "CC0-1.0 (fictional)"}
                                                       for n, k in [("synthetic_mini.fa", "REFERENCE_GENOME"), ("synthetic_genes.gff3", "GENE_MODEL"), ("clinvar_synthetic.vcf", "EVIDENCE_SNAPSHOT"), ("gnomad_synthetic.vcf", "EVIDENCE_SNAPSHOT"), ("civic (synthetic)", "EVIDENCE_SNAPSHOT"), ("synthetic_demo_study", "COHORT")]]))
    _ = man
    jdump(out / "admin/jobs.json", page([{"id": a["id"], "case_code": a["case_code"], "status": a["status"], "stage": a["current_stage"], "created_at": a["created_at"], "finished_at": a["finished_at"], "attempts": 1, "error_code": a["error_code"]} for a in analyses]))
    audit = []
    for a in analyses:
        audit.append({"id": uid("audit", a["id"], "c"), "at": a["created_at"], "actor": "Demo Analyst", "action": "analysis.created", "entity": f"analysis:{a['id']}", "detail": a["case_code"]})
        audit.append({"id": uid("audit", a["id"], "f"), "at": a["finished_at"], "actor": "system", "action": f"analysis.{a['status'].lower()}", "entity": f"analysis:{a['id']}", "detail": a["error_code"] or ""})
    jdump(out / "admin/audit.json", page(sorted(audit, key=lambda r: r["at"], reverse=True)))
    gcount = Counter(v["gene_symbol"] for v in all_variants if v["gene_symbol"])
    jdump(out / "search.json", {"genes": [{"gene": g, "n_variants": n} for g, n in gcount.items()], "variants": [v for v in all_variants if v["gene_symbol"]], "cases": cases})
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"static demo data written to {out} ({len(analyses)} analyses, {len(all_variants)} variants)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "apps" / "web" / "public" / "demo-data"))
    main(Path(ap.parse_args().out))
