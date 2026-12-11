"""Cohort context from a cBioPortal-format study folder (public studies downloaded by the user). Gene/protein-level only."""
from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any

from pipeline.schemas.models import SourceFormatError

_AA1 = {"Ala": "A", "Arg": "R", "Asn": "N", "Asp": "D", "Cys": "C", "Gln": "Q", "Glu": "E", "Gly": "G", "His": "H", "Ile": "I", "Leu": "L", "Lys": "K",
        "Met": "M", "Phe": "F", "Pro": "P", "Ser": "S", "Thr": "T", "Trp": "W", "Tyr": "Y", "Val": "V", "Ter": "*"}


def hgvsp_to_short(p: str | None) -> str | None:
    """p.Arg40Gln -> p.R40Q ; p.Trp60Ter -> p.W60* ; None if not a simple substitution."""
    if not p:
        return None
    m = re.fullmatch(r"p\.([A-Z][a-z]{2})(\d+)([A-Z][a-z]{2})", p)
    if not m or m.group(1) not in _AA1 or m.group(3) not in _AA1:
        return None
    return f"p.{_AA1[m.group(1)]}{m.group(2)}{_AA1[m.group(3)]}"


def _kv(path: Path) -> dict[str, str]:
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip()
    return out


class CohortProvider:
    name = "cBioPortal-format cohort"
    terms_url = "https://docs.cbioportal.org/user-guide/faq/#what-are-the-data-use-terms"

    def __init__(self, study_dir: str | Path, *, retrieved_at: str | None = None, release_version: str | None = None):
        d = Path(study_dir)
        self.available, self.reason = d.is_dir(), None
        self.study_id = self.study_name = None
        self.n_profiled = 0
        self.build = None
        self.gene: dict[str, set[str]] = {}
        self.protein: dict[tuple[str, str], set[str]] = {}
        self.retrieved_at, self.release_version = retrieved_at, release_version
        if not self.available:
            self.reason = "study folder not found"
            return
        meta = _kv(d / "meta_study.txt")
        self.study_id, self.study_name = meta.get("cancer_study_identifier"), meta.get("name")
        seq = d / "cases_sequenced.txt"
        if seq.is_file():
            ids = _kv(seq).get("case_list_ids", "").split()
            self.n_profiled = len(set(ids))
        if not self.n_profiled:
            raise SourceFormatError("cohort denominator unknown: provide cases_sequenced.txt (sequenced sample list)")
        with open(d / "data_mutations.txt", newline="", encoding="utf-8") as fh:
            rd = csv.DictReader(fh, delimiter="\t")
            need = {"Hugo_Symbol", "Tumor_Sample_Barcode"}
            if not need <= set(rd.fieldnames or []):
                raise SourceFormatError(f"data_mutations.txt missing columns {sorted(need - set(rd.fieldnames or []))}")
            for r in rd:
                s, g = r["Tumor_Sample_Barcode"], r["Hugo_Symbol"]
                self.gene.setdefault(g, set()).add(s)
                if r.get("HGVSp_Short"):
                    self.protein.setdefault((g, r["HGVSp_Short"]), set()).add(s)
                self.build = self.build or r.get("NCBI_Build")

    def info(self) -> dict[str, Any]:
        return {"name": self.name, "kind": "cohort", "status": "AVAILABLE" if self.available else "UNAVAILABLE", "reason": self.reason, "study_id": self.study_id,
                "release_version": self.release_version, "retrieved_at": self.retrieved_at, "assembly": self.build, "n_profiled": self.n_profiled, "terms_url": self.terms_url,
                "synthetic": bool(self.study_id and self.study_id.startswith("synthetic")), "usable": self.available}

    def lookup(self, gene: str | None, hgvs_p: str | None) -> dict[str, Any] | None:
        if not self.available or not gene:
            return None
        n_gene = len(self.gene.get(gene, ()))
        short = hgvsp_to_short(hgvs_p)
        n_prot = len(self.protein.get((gene, short), ())) if short else None
        return {"study_id": self.study_id, "study_name": self.study_name, "gene": gene, "n_profiled": self.n_profiled, "n_gene_mutated": n_gene,
                "gene_frequency": n_gene / self.n_profiled, "protein_change": short, "n_protein_change": n_prot,
                "protein_change_frequency": (n_prot / self.n_profiled) if n_prot is not None else None, "cohort_build": self.build,
                "scope": "gene-level and exact protein-change match by symbol; transcript/build differences between the cohort and this run are not reconciled"}
