"""Build evidence/annotation objects from a run configuration dict (JSON-serialisable; contains NO secrets)."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from pipeline.adapters.cohort import CohortProvider
from pipeline.adapters.evidence import ClinVarProvider, CivicProvider, EvidenceProvider, GnomadProvider, LicensedSourceProvider
from pipeline.adapters.reference import FastaReference
from pipeline.stages.annotate import GeneModelAnnotator, VepAnnotator
from pipeline.utils import sha256_file

PROFILE_DIR = Path(__file__).resolve().parents[1] / "profiles"


def load_profile(name_or_path: str | Path) -> dict[str, Any]:
    p = Path(name_or_path)
    if not p.is_file():
        p = PROFILE_DIR / f"{str(name_or_path).replace('-', '_')}.json"
    return json.loads(p.read_text(encoding="utf-8"))


def build_reference(cfg: dict[str, Any]) -> FastaReference:
    return FastaReference(cfg["reference"]["fasta"], cfg["reference"]["build"])


def build_annotator(cfg: dict[str, Any], ref: FastaReference) -> Any:
    a = cfg["annotation"]
    if a["engine"] == "genemodel":
        return GeneModelAnnotator(a["gff3"], ref)
    if a["engine"] == "vep":
        return VepAnnotator(cmd=a.get("cmd", "vep"), cache_dir=a["cache_dir"], cache_version=a["cache_version"], assembly=ref.build, fasta=cfg["reference"]["fasta"],
                            extra_args=tuple(a.get("extra_args", ())))
    raise ValueError(f"unknown annotation engine {a['engine']!r}")


def build_providers(cfg: dict[str, Any], ref: FastaReference) -> list[EvidenceProvider]:
    ev, asm = cfg.get("evidence", {}), ref.build
    stale = cfg.get("profile", {}).get("stale_after_days", 180)
    out: list[EvidenceProvider] = []

    def common(c: dict[str, Any]) -> dict[str, Any]:
        return {"assembly": c.get("assembly", asm), "release_version": c.get("release_version"), "retrieved_at": c.get("retrieved_at"), "coverage": c.get("coverage", "subset"), "stale_after_days": stale}

    if "clinvar" in ev:
        out.append(ClinVarProvider(ev["clinvar"]["path"], ref if ev["clinvar"].get("renormalize", True) else None, **common(ev["clinvar"])))
    if "gnomad" in ev:
        out.append(GnomadProvider(ev["gnomad"]["path"], ref if ev["gnomad"].get("renormalize", True) else None, fields=ev["gnomad"].get("fields"), **common(ev["gnomad"])))
    if "civic" in ev:
        c = ev["civic"]
        out.append(CivicProvider(c["variants"], c["evidence"], ref, column_map=c.get("column_map"), **common(c)))
    out.append(LicensedSourceProvider("COSMIC", "https://cancer.sanger.ac.uk/cosmic/license", assembly=asm))
    out.append(LicensedSourceProvider("OncoKB", "https://www.oncokb.org/terms", assembly=asm, token_present=bool(os.environ.get("ONCOKB_API_TOKEN"))))
    return out


def build_cohort(cfg: dict[str, Any]) -> CohortProvider | None:
    c = cfg.get("cohort")
    return CohortProvider(c["study_dir"], retrieved_at=c.get("retrieved_at"), release_version=c.get("release_version")) if c else None


def config_snapshot(cfg: dict[str, Any]) -> dict[str, Any]:
    """Serialisable snapshot with file checksums (paths reduced to names) -- safe to store and show."""
    snap = json.loads(json.dumps(cfg, default=str))
    snap.pop("out_dir", None)
    snap.pop("run_id", None)
    sums: dict[str, str] = {}

    def walk(o: Any, trail: str) -> None:
        if isinstance(o, dict):
            for k, v in list(o.items()):
                if isinstance(v, str) and k in {"fasta", "gff3", "path", "variants", "evidence", "vcf_path"} and Path(v).is_file():
                    sums[f"{trail}.{k}"] = sha256_file(v)
                    o[k] = Path(v).name
                elif isinstance(v, str) and k in {"study_dir", "cache_dir"}:
                    o[k] = Path(v).name
                else:
                    walk(v, f"{trail}.{k}")

    walk(snap, "cfg")
    snap["file_sha256"] = sums
    return snap
