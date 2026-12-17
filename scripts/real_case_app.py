#!/usr/bin/env python3
"""Use the real-data test case (scripts/real_case.py prepare) through the web application running on this machine.

  python scripts/real_case_app.py register     # put the real genome, gene model and ClinVar subset into the app's database (run with the API's environment)
  python scripts/real_case_app.py create-case  # create the case and sample for the analyst account through the running API

`scripts/real_local.sh` sets the environment, starts the API and calls `register` for you. Research use only.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "apps" / "api")]

PROFILE_NAME, PROFILE_VERSION = "tcga-masked-maf-v1", "1.0.0"
TUMOR_TYPES = {"TCGA-SKCM": ("Cutaneous melanoma", "DOID:8923"), "TCGA-LUAD": ("Lung adenocarcinoma", "DOID:3910"), "TCGA-COAD": ("Colon adenocarcinoma", "DOID:234"),
               "TCGA-BRCA": ("Breast carcinoma", "DOID:3459"), "TCGA-LGG": ("Brain lower grade glioma", "DOID:3070"), "TCGA-STAD": ("Stomach adenocarcinoma", "DOID:3717")}


def case_meta(d: Path) -> dict:
    return json.loads((d / "case.json").read_text())


def register_profile(db) -> bool:  # noqa: ANN001
    """Same rules as default-somatic-v1, but TMB without a germline filter: for inputs (TCGA masked MAF) that carry no matched-normal read counts and are germline-filtered upstream."""
    from sqlalchemy import select

    from app.models import PipelineProfile
    from pipeline.workflows.config import load_profile
    if db.scalars(select(PipelineProfile).where(PipelineProfile.name == PROFILE_NAME, PipelineProfile.version == PROFILE_VERSION)).first():
        return False
    cfg = load_profile("default-somatic-v1")
    cfg.update(name=PROFILE_NAME, version=PROFILE_VERSION, description="default-somatic-v1 with TMB computed without a germline filter (germline_handling: none_acknowledged). For TCGA masked somatic MAF conversions.")
    cfg["tmb_policy"] = {**cfg["tmb_policy"], "germline_handling": "none_acknowledged"}
    db.add(PipelineProfile(name=PROFILE_NAME, version=PROFILE_VERSION, config=cfg, is_active=True))
    return True


def register_datasets(db, d: Path, meta: dict) -> list[str]:  # noqa: ANN001
    from sqlalchemy import select

    from app.models import ReferenceDataset
    d, build = d.resolve(), meta["build"]
    release, retrieved = f"clinvar-{meta['clinvar_file_date']}", f"{meta['clinvar_file_date']}T00:00:00+00:00"
    specs = [
        ("GRCh38 primary assembly (Ensembl)", "REFERENCE_GENOME", "ensembl-GRCh38", {"fasta": str(d / "genome.fa")}, "Ensembl (open); see the Ensembl data-use policy"),
        ("Panel gene model (Ensembl)", "GENE_MODEL", "ensembl-panel", {"gff3": str(d / "panel_genes.gff3")}, "Ensembl (open)"),
        ("ClinVar (panel subset)", "EVIDENCE_SNAPSHOT", release, {"provider": "clinvar", "path": str(d / "clinvar_panel.vcf"), "release_version": release, "retrieved_at": retrieved, "coverage": "subset"}, "NCBI ClinVar (public domain, see NCBI policies)"),
    ]
    made = []
    for name, kind, version, cfg, lic in specs:
        if db.scalars(select(ReferenceDataset).where(ReferenceDataset.name == name, ReferenceDataset.version == version)).first() is None:
            db.add(ReferenceDataset(name=name, kind=kind, assembly=build, version=version, status="AVAILABLE", license=lic, synthetic=False, config=cfg))
            made.append(name)
    if register_profile(db):
        made.append(f"profile {PROFILE_NAME}")
    db.commit()
    return made


def cmd_register(a: argparse.Namespace) -> None:
    from app.db import session_factory
    d = Path(a.dir)
    meta = case_meta(d)
    for need in ("genome.fa", "panel_genes.gff3", "clinvar_panel.vcf", meta["vcf"]):
        if not (d / need).is_file():
            sys.exit(f"missing {d / need}: run `python scripts/real_case.py prepare` first")
    with session_factory()() as db:
        made = register_datasets(db, d, meta)
    print("registered:", ", ".join(made) if made else "nothing new (already registered)")


def http(base: str, path: str, body: dict | None = None, token: str | None = None) -> dict:
    req = urllib.request.Request(f"{base}/api/v1{path}", data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})  # noqa: S310
    with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310
        return json.load(r)


def cmd_create_case(a: argparse.Namespace) -> None:
    import os
    d = Path(a.dir)
    meta = case_meta(d)
    token = http(a.api, "/auth/login", {"email": a.email, "password": a.password or os.environ.get("ONCO_DEMO_PASSWORD", "Demo-Passphrase-123")})["access_token"]
    project = http(a.api, "/projects", token=token)["items"][0]["id"]
    tumor_type, doid = TUMOR_TYPES.get(meta["project"], (meta["project"], None))
    case_code = "-".join(meta["tumor"].split("-")[:3])  # TCGA-EE-A2MT (the patient/case part of the barcode)
    case = http(a.api, "/cases", {"project_id": project, "case_code": case_code, "tumor_type": tumor_type, "disease_ontology_id": doid}, token)
    sample = http(a.api, f"/cases/{case['id']}/samples", {"sample_code": meta["tumor"], "sample_type": "TUMOR", "assay_type": "WES-derived panel (TCGA exome restricted to cancer genes)",
                                                         "panel_name": "onco-80-gene-panel", "callable_bases": meta["territory_bases"], "reference_build": meta["build"],
                                                         "vcf_sample_name": meta["tumor"], "normal_sample": meta["normal"]}, token)
    print(f"created case {case_code} and sample {sample['sample_code']}.")
    print(f"next, in the browser (http://localhost:4310, signed in as {a.email}):")
    print(f"  New Analysis -> case {case_code} -> upload {d / meta['vcf']} -> Validate -> Continue -> profile '{PROFILE_NAME}' -> Run analysis")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("register")
    r.add_argument("--dir", default=str(ROOT / "datasets" / "real"))
    r.set_defaults(fn=cmd_register)
    c = sub.add_parser("create-case")
    c.add_argument("--dir", default=str(ROOT / "datasets" / "real"))
    c.add_argument("--api", default="http://127.0.0.1:8000")
    c.add_argument("--email", default="analyst@example.org")
    c.add_argument("--password", default=None)
    c.set_defaults(fn=cmd_create_case)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
