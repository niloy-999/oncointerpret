"""Register/list reference datasets (real-data mode).  python -m app.datasets_cli add|list ...

Example:
  python -m app.datasets_cli add --kind REFERENCE_GENOME --name GRCh38-ensembl112 --assembly GRCh38 --version ensembl-112 \\
      --config '{"fasta": "/data/Homo_sapiens.GRCh38.dna.primary_assembly.fa"}'
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy import select

from app.db import session_factory
from app.models import DATASET_KINDS, ReferenceDataset

PATH_KEYS = {"fasta", "gff3", "path", "variants", "evidence", "study_dir"}


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("--kind", required=True, choices=DATASET_KINDS)
    a.add_argument("--name", required=True)
    a.add_argument("--assembly")
    a.add_argument("--version", required=True)
    a.add_argument("--license", default=None)
    a.add_argument("--config", required=True, help="JSON; for EVIDENCE_SNAPSHOT include provider (clinvar|gnomad|civic), release_version, retrieved_at, coverage (subset|full)")
    sub.add_parser("list")
    ns = ap.parse_args()
    with session_factory()() as db:
        if ns.cmd == "list":
            for d in db.scalars(select(ReferenceDataset).order_by(ReferenceDataset.kind, ReferenceDataset.name)):
                print(f"{d.kind:18s} {d.name:32s} {d.assembly or '-':12s} {d.version or '-':16s} {d.status}")
            return 0
        cfg = json.loads(ns.config)
        missing = [f"{k}={v}" for k, v in cfg.items() if k in PATH_KEYS and isinstance(v, str) and not Path(v).exists()]
        if missing:
            print("error: path(s) do not exist on this host: " + ", ".join(missing), file=sys.stderr)
            return 2
        if ns.kind == "EVIDENCE_SNAPSHOT" and not {"provider", "release_version", "retrieved_at"} <= set(cfg):
            print("error: EVIDENCE_SNAPSHOT config needs provider, release_version and retrieved_at (provenance is mandatory)", file=sys.stderr)
            return 2
        db.add(ReferenceDataset(name=ns.name, kind=ns.kind, assembly=ns.assembly, version=ns.version, license=ns.license, status="AVAILABLE", synthetic=False, config=cfg))
        db.commit()
        print("registered", ns.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
