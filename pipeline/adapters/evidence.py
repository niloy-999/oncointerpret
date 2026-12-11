"""Evidence providers. Every record carries source, record id, retrieval time, release, parser version.

Providers read LOCAL snapshots (official downloads or the synthetic fixtures). No scraping; licensed sources (COSMIC, OncoKB)
are represented by providers that report LICENSE_REQUIRED and never return records.
"""
from __future__ import annotations

import csv
from collections import defaultdict
from datetime import datetime, UTC
from pathlib import Path
from typing import Any

from pipeline.adapters.reference import FastaReference
from pipeline.adapters.vcf import read_vcf
from pipeline.schemas.models import SourceFormatError, SourceStatus
from pipeline.stages.normalize import normalize_allele, parse_key
from pipeline.utils import parse_iso, sha256_file

PARSER_VERSION = "1.0.0"
CLINVAR_REVIEW_STARS = {
    "practice_guideline": 4, "reviewed_by_expert_panel": 3, "criteria_provided,_multiple_submitters,_no_conflicts": 2,
    "criteria_provided,_single_submitter": 1, "criteria_provided,_conflicting_classifications": 1, "criteria_provided,_conflicting_interpretations": 1,
    "no_assertion_criteria_provided": 0, "no_classification_provided": 0, "no_classification_for_the_individual_variant": 0,
}


class EvidenceProvider:
    name = "base"
    kind = "variant"
    terms_url = ""

    def __init__(self, *, assembly: str, release_version: str | None, retrieved_at: str | None, coverage: str = "subset", stale_after_days: int = 180):
        self.assembly, self.release_version, self.retrieved_at = assembly, release_version, retrieved_at
        self.coverage, self.stale_after_days = coverage, stale_after_days
        self.n_records, self.checksum, self.reason, self.base_status = 0, None, None, SourceStatus.AVAILABLE

    def info(self, run_assembly: str, now: datetime | None = None) -> dict[str, Any]:
        status, reason = self.base_status, self.reason
        if status == SourceStatus.AVAILABLE and self.assembly != run_assembly:
            status, reason = SourceStatus.ASSEMBLY_MISMATCH, f"source assembly {self.assembly} != run assembly {run_assembly}; source not used"
        stale = False
        if status == SourceStatus.AVAILABLE and self.retrieved_at:
            age = ((now or datetime.now(UTC)) - parse_iso(self.retrieved_at)).days
            stale = age > self.stale_after_days
            if stale:
                status, reason = SourceStatus.STALE, f"snapshot retrieved {age} days ago (> {self.stale_after_days}); results shown but may be outdated"
        return {"name": self.name, "kind": self.kind, "status": status.value, "reason": reason, "release_version": self.release_version, "retrieved_at": self.retrieved_at,
                "assembly": self.assembly, "coverage": self.coverage, "terms_url": self.terms_url, "n_records": self.n_records, "checksum": self.checksum,
                "synthetic": bool(self.release_version and self.release_version.upper().startswith("SYNTHETIC")), "usable": status in (SourceStatus.AVAILABLE, SourceStatus.STALE)}

    def lookup(self, key: str) -> list[dict[str, Any]]:
        return []

    def _rec(self, **kw: Any) -> dict[str, Any]:
        base = {"source": self.name, "source_record_id": None, "source_url": None, "evidence_category": None, "evidence_type": None, "disease_context": None, "therapy": None,
                "evidence_level": None, "assertion": None, "direction": None, "significance": None, "statement": None, "review_status": None, "review_stars": None,
                "retrieved_at": self.retrieved_at, "source_release": self.release_version, "parser_version": PARSER_VERSION, "payload": {}}
        base.update(kw)
        return base


def _norm_key(assembly: str, contig: str, pos: int, ref: str, alt: str, reference: FastaReference | None) -> str | None:
    if reference is not None:
        c, _ = reference.resolve_contig(contig)
        if c is None:
            return None
        try:
            pos, ref, alt = normalize_allele(lambda a, b, c=c: reference.fetch(c, a, b), pos, ref, alt)
        except ValueError:
            return None
        contig = c
    return f"{assembly}:{contig}:{pos}:{ref}:{alt}"


class ClinVarProvider(EvidenceProvider):
    name = "ClinVar"
    terms_url = "https://www.ncbi.nlm.nih.gov/home/about/policies/"

    def __init__(self, path: str | Path, reference: FastaReference | None = None, **kw: Any):
        super().__init__(**kw)
        self.index: dict[str, list[dict[str, Any]]] = defaultdict(list)
        p = Path(path)
        if not p.is_file():
            self.base_status, self.reason = SourceStatus.UNAVAILABLE, "snapshot file not found"
            return
        header, recs = read_vcf(p)
        if "CLNSIG" not in header.info:
            raise SourceFormatError("ClinVar snapshot lacks INFO CLNSIG header; expected the ClinVar VCF format")
        file_date = (header.meta.get("fileDate") or [None])[0]
        self.release_version = self.release_version or (f"fileDate={file_date}" if file_date else None)
        for r in recs:
            for ai, alt in enumerate(r.alts):  # noqa: B007
                key = _norm_key(self.assembly, r.chrom, r.pos, r.ref, alt, reference)
                if not key:
                    continue
                info = r.info
                clnsig = str(info.get("CLNSIG", "")).split(",")[0]
                rev = str(info.get("CLNREVSTAT", "")).split("|")[0]
                dn = str(info.get("CLNDN", "")).replace("_", " ").replace("|", "; ")
                self.index[key].append(self._rec(
                    source_record_id=r.id, source_url=(f"https://www.ncbi.nlm.nih.gov/clinvar/variation/{r.id}/" if r.id and r.id.isdigit() else None),
                    evidence_category="CLINICAL_SIGNIFICANCE", evidence_type="GERMLINE_CLASSIFICATION", disease_context=dn or None, assertion=clnsig.replace("_", " ") or None,
                    review_status=rev.replace("_", " ") or None, review_stars=CLINVAR_REVIEW_STARS.get(rev.split("|")[0]),
                    statement=f"ClinVar {clnsig.replace('_', ' ')} ({rev.replace('_', ' ')})",
                    payload={"allele_id": info.get("ALLELEID"), "gene_info": info.get("GENEINFO"), "clnsig_raw": info.get("CLNSIG"), "clnrevstat_raw": info.get("CLNREVSTAT")}))
                self.n_records += 1
        self.checksum = sha256_file(p)

    def lookup(self, key: str) -> list[dict[str, Any]]:
        return list(self.index.get(key, []))


class GnomadProvider(EvidenceProvider):
    name = "gnomAD"
    terms_url = "https://gnomad.broadinstitute.org/policies"

    def __init__(self, path: str | Path, reference: FastaReference | None = None, fields: dict[str, str] | None = None, **kw: Any):
        super().__init__(**kw)
        self.fields = {"af": "AF", "ac": "AC", "an": "AN", "hom": "nhomalt", "grpmax": "AF_grpmax", **(fields or {})}
        self.index: dict[str, dict[str, Any]] = {}
        p = Path(path)
        if not p.is_file():
            self.base_status, self.reason = SourceStatus.UNAVAILABLE, "snapshot file not found"
            return
        header, recs = read_vcf(p)
        if self.fields["af"] not in header.info:
            raise SourceFormatError(f"gnomAD snapshot lacks INFO {self.fields['af']}; configure `fields` for your release")
        for r in recs:
            for ai, alt in enumerate(r.alts):
                key = _norm_key(self.assembly, r.chrom, r.pos, r.ref, alt, reference)
                if not key:
                    continue

                def pick(f: str) -> float | None:
                    v = r.info.get(self.fields.get(f, ""))  # noqa: B023
                    if v is None or v is True:
                        return None
                    parts = str(v).split(",")
                    try:
                        return float(parts[ai] if len(parts) > ai else parts[0])  # noqa: B023
                    except ValueError:
                        return None

                self.index[key] = {"af": pick("af"), "ac": pick("ac"), "an": pick("an"), "hom": pick("hom"), "grpmax": pick("grpmax")}
                self.n_records += 1
        self.checksum = sha256_file(p)

    def lookup(self, key: str) -> list[dict[str, Any]]:
        d = self.index.get(key)
        if d is None:
            return []
        txt = f"AF={d['af']:.3g}" + (f" (AC={int(d['ac'])}/AN={int(d['an'])})" if d["ac"] is not None and d["an"] else "")
        return [self._rec(source_record_id=key, evidence_category="POPULATION_FREQUENCY", evidence_type="ALLELE_FREQUENCY", assertion=txt, statement="Population allele frequency (not a clinical classification)", payload=d)]


CIVIC_VAR_COLS = {"variant_id": "variant_id", "gene": "gene", "variant_name": "variant_name", "chromosome": "chromosome", "start": "start", "stop": "stop",
                  "reference_bases": "reference_bases", "variant_bases": "variant_bases", "reference_build": "reference_build", "url": "variant_civic_url"}
CIVIC_EV_COLS = {"evidence_id": "evidence_id", "variant_id": "variant_id", "disease": "disease", "doid": "doid", "therapies": "therapies", "evidence_type": "evidence_type",
                 "evidence_direction": "evidence_direction", "evidence_level": "evidence_level", "significance": "significance", "evidence_statement": "evidence_statement",
                 "citation": "citation", "evidence_status": "evidence_status", "variant_origin": "variant_origin", "url": "evidence_civic_url"}
_CIVIC_CATEGORY = {"PREDICTIVE": "THERAPEUTIC_ASSOCIATION", "PROGNOSTIC": "PROGNOSTIC", "DIAGNOSTIC": "DIAGNOSTIC", "PREDISPOSING": "GERMLINE_PREDISPOSITION",
                   "ONCOGENIC": "FUNCTIONAL", "FUNCTIONAL": "FUNCTIONAL"}


def _read_tsv(path: Path, colmap: dict[str, str], required: list[str]) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as fh:
        rd = csv.DictReader(fh, delimiter="\t")
        missing = [colmap[r] for r in required if colmap[r] not in (rd.fieldnames or [])]
        if missing:
            raise SourceFormatError(f"{path.name}: missing required columns {missing}; use `column_map` to adapt to your release", details={"missing": missing})
        return list(rd)


class CivicProvider(EvidenceProvider):
    """Reads a CIViC-style interchange snapshot: variants table (coordinates) + evidence table (see docs/pipeline-methods.md)."""

    name = "CIViC"
    terms_url = "https://civicdb.org/about"

    def __init__(self, variants_path: str | Path, evidence_path: str | Path, reference: FastaReference | None = None, column_map: dict[str, dict[str, str]] | None = None,
                 include_statuses: tuple[str, ...] = ("accepted",), **kw: Any):
        super().__init__(**kw)
        vp, ep = Path(variants_path), Path(evidence_path)
        self.index: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.n_skipped_other_build = 0
        if not (vp.is_file() and ep.is_file()):
            self.base_status, self.reason = SourceStatus.UNAVAILABLE, "snapshot file(s) not found"
            return
        vcm = {**CIVIC_VAR_COLS, **((column_map or {}).get("variants", {}))}
        ecm = {**CIVIC_EV_COLS, **((column_map or {}).get("evidence", {}))}
        vrows = _read_tsv(vp, vcm, ["variant_id", "gene", "chromosome", "start", "reference_bases", "variant_bases", "reference_build"])
        erows = _read_tsv(ep, ecm, ["evidence_id", "variant_id", "evidence_type", "evidence_level", "evidence_status"])
        keys: dict[str, tuple[str, dict[str, str]]] = {}
        for v in vrows:
            if v[vcm["reference_build"]] != self.assembly:
                self.n_skipped_other_build += 1
                continue
            ref, alt = v[vcm["reference_bases"]].strip().upper(), v[vcm["variant_bases"]].strip().upper()
            if not ref or not alt or not v[vcm["start"]].isdigit():
                continue
            k = _norm_key(self.assembly, v[vcm["chromosome"]], int(v[vcm["start"]]), ref, alt, reference)
            if k:
                keys[v[vcm["variant_id"]]] = (k, v)
        for e in erows:
            if e[ecm["evidence_status"]].lower() not in include_statuses or e[ecm["variant_id"]] not in keys:
                continue
            k, v = keys[e[ecm["variant_id"]]]
            etype = e[ecm["evidence_type"]].upper()
            ther = e.get(ecm["therapies"], "") or None
            self.index[k].append(self._rec(
                source_record_id=f"EID{e[ecm['evidence_id']]}", source_url=e.get(ecm["url"]) or None, evidence_category=_CIVIC_CATEGORY.get(etype, "OTHER"), evidence_type=etype,
                disease_context=e.get(ecm["disease"]) or None, therapy=ther, evidence_level=e[ecm["evidence_level"]] or None, assertion=e.get(ecm["significance"]) or None,
                direction=e.get(ecm["evidence_direction"]) or None, significance=e.get(ecm["significance"]) or None, statement=e.get(ecm["evidence_statement"]) or None,
                payload={"variant_id": v[vcm["variant_id"]], "variant_name": v.get(vcm["variant_name"]), "gene": v[vcm["gene"]], "doid": e.get(ecm["doid"]) or None,
                         "variant_origin": e.get(ecm["variant_origin"]) or None, "citation": e.get(ecm["citation"]) or None}))
            self.n_records += 1
        self.checksum = sha256_file(vp)[:16] + sha256_file(ep)[:16]

    def lookup(self, key: str) -> list[dict[str, Any]]:
        return list(self.index.get(key, []))


class LicensedSourceProvider(EvidenceProvider):
    """Placeholder for sources whose terms require registration/licence (COSMIC, OncoKB). Never fabricates records."""

    def __init__(self, name: str, terms_url: str, *, assembly: str, token_present: bool = False):
        super().__init__(assembly=assembly, release_version=None, retrieved_at=None, coverage="none")
        self.name, self.terms_url = name, terms_url
        self.base_status = SourceStatus.LICENSE_REQUIRED
        self.reason = (f"{name} requires a licence/API access under its terms. " + ("A credential was detected but the licensed adapter is not implemented in this release." if token_present else "No credential configured; source not queried."))


def aggregate_evidence(variants: list[dict[str, Any]], providers: list[EvidenceProvider], run_assembly: str, now: datetime | None = None) -> dict[str, Any]:
    sources, evidence, errors = [], {}, {}
    usable = []
    for p in providers:
        info = p.info(run_assembly, now)
        sources.append(info)
        if info["usable"]:
            usable.append(p)
    for v in variants:
        recs: list[dict[str, Any]] = []
        for p in usable:
            try:
                recs += p.lookup(v["key"])
            except Exception as exc:  # a single provider failure must not abort the run
                errors.setdefault(p.name, f"{type(exc).__name__}")
        if recs:
            evidence[v["key"]] = recs
    for s in sources:
        if s["name"] in errors:
            s["status"], s["reason"], s["usable"] = SourceStatus.ERROR.value, f"lookup error: {errors[s['name']]}", False
    return {"sources": sources, "evidence": evidence}


def derive_gene_drug(evidence: dict[str, list[dict[str, Any]]], annotations: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Gene-drug evidence = therapeutic-association records from sources, shown as RESEARCH INFORMATION (never a recommendation)."""
    out = []
    for key, recs in evidence.items():
        gene = next((a["gene_symbol"] for a in annotations.get(key, []) if a.get("gene_symbol")), None)
        for r in recs:
            if r["evidence_category"] == "THERAPEUTIC_ASSOCIATION" and r.get("therapy"):
                out.append({"variant_key": key, "gene_symbol": gene, "alteration": r["payload"].get("variant_name"), "therapy": r["therapy"], "disease_context": r["disease_context"],
                            "evidence_level": r["evidence_level"], "direction": r["direction"], "significance": r["significance"], "source": r["source"],
                            "source_record_id": r["source_record_id"], "source_url": r["source_url"], "retrieved_at": r["retrieved_at"], "source_release": r["source_release"],
                            "notice": "Research information from a curated source; not a treatment recommendation."})
    return out


__all__ = ["ClinVarProvider", "GnomadProvider", "CivicProvider", "LicensedSourceProvider", "aggregate_evidence", "derive_gene_drug", "parse_key"]
