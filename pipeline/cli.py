"""Command line interface:  python -m pipeline.cli {demo|run|validate} ..."""
from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path
from typing import Any

from pipeline import RESEARCH_USE_NOTICE
from pipeline.workflows.config import load_profile
from pipeline.workflows.runner import run_pipeline

ROOT = Path(__file__).resolve().parents[1]
SYN = ROOT / "datasets" / "synthetic"


def synthetic_config(vcf: Path, sample: dict[str, Any], out: Path, run_id: str | None = None, profile: str = "default-somatic-v1") -> dict[str, Any]:
    meta = {"assembly": "SYNTHETIC-MINI-1", "release_version": "SYNTHETIC-FIXTURE-1", "retrieved_at": "2026-01-01T00:00:00+00:00"}
    return {
        "run_id": run_id or str(uuid.uuid4()), "vcf_path": str(vcf), "out_dir": str(out), "sample": sample, "profile": load_profile(profile),
        "reference": {"fasta": str(SYN / "reference" / "synthetic_mini.fa"), "build": "SYNTHETIC-MINI-1"},
        "annotation": {"engine": "genemodel", "gff3": str(SYN / "annotation" / "synthetic_genes.gff3")},
        "evidence": {"clinvar": {"path": str(SYN / "evidence" / "clinvar_synthetic.vcf"), "coverage": "subset", **meta}, "gnomad": {"path": str(SYN / "evidence" / "gnomad_synthetic.vcf"), "coverage": "subset", **meta},
                     "civic": {"variants": str(SYN / "evidence" / "civic_variants.tsv"), "evidence": str(SYN / "evidence" / "civic_evidence.tsv"), "coverage": "subset", **meta}},
        "cohort": {"study_dir": str(SYN / "cohort" / "synthetic_demo_study"), "release_version": "SYNTHETIC-FIXTURE-1", "retrieved_at": meta["retrieved_at"]},
    }


DEMO_SAMPLES = {
    "SAMPLE-TUMOR-001": {"sample_code": "SAMPLE-TUMOR-001", "sample_type": "TUMOR", "assay_type": "SYNTHETIC-PANEL", "panel_name": "synthetic-panel-v1", "callable_bases": None, "tumor_type": "Synthetic carcinoma (demo)",
                         "disease_ontology_id": "SYNTHETIC:0001", "reference_build": "SYNTHETIC-MINI-1", "vcf_sample_name": "SAMPLE-TUMOR-001", "normal_sample": None, "vcf": "tumor_only_001.vcf"},
    "SAMPLE-TUMOR-002": {"sample_code": "SAMPLE-TUMOR-002", "sample_type": "TUMOR", "assay_type": "SYNTHETIC-PANEL", "panel_name": "synthetic-panel-v1", "callable_bases": 1_000_000, "tumor_type": "Synthetic carcinoma (demo)",
                         "disease_ontology_id": "SYNTHETIC:0001", "reference_build": "SYNTHETIC-MINI-1", "vcf_sample_name": "SAMPLE-TUMOR-002", "normal_sample": "SAMPLE-NORMAL-002", "vcf": "tumor_normal_002.vcf"},
}


def cmd_demo(a: argparse.Namespace) -> int:
    print(RESEARCH_USE_NOTICE, "(synthetic demonstration data)")
    for code, s in DEMO_SAMPLES.items():
        sm = {k: v for k, v in s.items() if k != "vcf"}
        out = Path(a.out) / code
        res = run_pipeline(synthetic_config(SYN / "vcf" / s["vcf"], sm, out), resume=False)
        b = {x["biomarker_type"]: x["status"] for x in res["biomarkers"]}
        print(f"{code}: {res['status']}  variants={res['summary']['n_variants'] if res['summary'] else 0}  biomarkers={b}  -> {out}")
        if res["status"] != "COMPLETED":
            return 1
    return 0


def cmd_run(a: argparse.Namespace) -> int:
    cfg = json.loads(Path(a.config).read_text())
    cfg.setdefault("run_id", str(uuid.uuid4()))
    cfg["out_dir"] = a.out
    if isinstance(cfg.get("profile"), str):
        cfg["profile"] = load_profile(cfg["profile"])
    res = run_pipeline(cfg, resume=a.resume)
    print(json.dumps({"status": res["status"], "error": res["error"], "out": a.out}, indent=1))
    return 0 if res["status"] == "COMPLETED" else 1


def cmd_validate(a: argparse.Namespace) -> int:
    from pipeline.adapters.reference import FastaReference
    from pipeline.adapters.vcf import validate_vcf
    ref = FastaReference(a.reference, a.build)
    rep = validate_vcf(a.vcf, reference=ref, declared_build=a.build).to_dict()
    print(json.dumps({k: rep[k] for k in ("status", "n_records", "issue_counts", "detected_build")}, indent=1))
    for i in rep["issues"][:20]:
        print(f"  [{i['severity']}] {i['code']} line={i['line']}: {i['message']}")
    return 0 if rep["ok"] else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="pipeline", description=RESEARCH_USE_NOTICE)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("demo", help="run the synthetic end-to-end demo")
    d.add_argument("--out", default="demo_output")
    d.set_defaults(fn=cmd_demo)
    r = sub.add_parser("run", help="run the pipeline from a JSON config")
    r.add_argument("--config", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--resume", action="store_true")
    r.set_defaults(fn=cmd_run)
    v = sub.add_parser("validate", help="validate a VCF against a reference")
    v.add_argument("--vcf", required=True)
    v.add_argument("--reference", required=True)
    v.add_argument("--build", required=True)
    v.set_defaults(fn=cmd_validate)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
