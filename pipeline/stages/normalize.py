"""Variant normalization: parsimony (trim) + left-alignment (Tan, Abecasis & Kang 2015, Bioinformatics 31:2202)
with multiallelic splitting and stable identity keys:  <assembly>:<contig>:<pos>:<ref>:<alt>
"""
from __future__ import annotations

import re
from typing import Any, Callable

from pipeline.adapters.reference import FastaReference
from pipeline.adapters.vcf import VcfHeader, VcfRecord, read_vcf, sample_metrics
from pipeline.schemas.models import PipelineError
from pipeline.stages.qc import DEFAULT_QC, evaluate_technical_filters

NORMALIZER_NAME = "oncointerpret-normalizer"
NORMALIZER_VERSION = "1.0.0"
_ACGT = re.compile(r"^[ACGT]+$")


class ReferenceMismatch(PipelineError):
    code = "REF_MISMATCH"


def normalize_allele(fetch: Callable[[int, int], str], pos: int, ref: str, alt: str) -> tuple[int, str, str]:
    """Normalise one (pos[1-based], ref, alt). `fetch(start0, end0)` returns reference bases (0-based half-open).

    1. trim common suffix; 2. when an allele becomes empty extend one base to the left from the
    reference and repeat; 3. trim common prefix while both alleles keep length >= 2.
    """
    ref, alt = ref.upper(), alt.upper()
    if ref == alt:
        raise ValueError("ALT equals REF")
    while True:
        changed = False
        if ref and alt and ref[-1] == alt[-1]:
            ref, alt = ref[:-1], alt[:-1]
            changed = True
        if not ref or not alt:
            if pos <= 1:  # cannot extend left of contig start: anchor on the following base instead
                nxt = fetch(pos - 1 + len(ref), pos + len(ref))
                ref, alt = ref + nxt, alt + nxt
                break
            base = fetch(pos - 2, pos - 1)
            ref, alt = base + ref, base + alt
            pos -= 1
            changed = True
        if not changed:
            break
    while len(ref) > 1 and len(alt) > 1 and ref[0] == alt[0]:
        ref, alt, pos = ref[1:], alt[1:], pos + 1
    return pos, ref, alt


def classify_variant(ref: str, alt: str) -> str:
    if len(ref) == 1 and len(alt) == 1:
        return "SNV"
    if len(ref) == len(alt):
        return "MNV"
    if len(ref) == 1 and alt.startswith(ref):
        return "INS"
    if len(alt) == 1 and ref.startswith(alt):
        return "DEL"
    return "COMPLEX"


def variant_key(assembly: str, chrom: str, pos: int, ref: str, alt: str) -> str:
    return f"{assembly}:{chrom}:{pos}:{ref}:{alt}"


def parse_key(key: str) -> dict[str, Any]:
    assembly, chrom, pos, ref, alt = key.rsplit(":", 4)
    return {"assembly": assembly, "chrom": chrom, "pos": int(pos), "ref": ref, "alt": alt}


def normalize_vcf(
    path: str,
    reference: FastaReference,
    *,
    vcf_sample_name: str | None = None,
    normal_sample_name: str | None = None,
    qc: dict[str, Any] | None = None,
    allow_contig_alias: bool = True,
) -> dict[str, Any]:
    """Stream a validated VCF -> normalized variants + sample observations. Nothing is silently dropped."""
    cfg = {**DEFAULT_QC, **(qc or {})}
    header, records = read_vcf(path)
    sample = vcf_sample_name or (header.samples[0] if len(header.samples) == 1 else None)
    assembly = reference.build
    variants: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    skipped: list[dict[str, Any]] = []
    n_records = n_changed = n_dups = 0
    for rec in records:
        n_records += 1
        contig, _ = reference.resolve_contig(rec.chrom, allow_contig_alias)
        if contig is None:
            raise ReferenceMismatch(f"contig {rec.chrom!r} not in reference (run validation first)", code="E_UNKNOWN_CONTIG")
        fetch = lambda a, b, c=contig: reference.fetch(c, a, b)  # noqa: E731
        for i, alt in enumerate(rec.alts):
            if not _ACGT.match(alt):
                skipped.append({"line": rec.line, "chrom": rec.chrom, "pos": rec.pos, "alt": alt[:20], "reason": "UNSUPPORTED_ALLELE"})
                continue
            expected = fetch(rec.pos - 1, rec.pos - 1 + len(rec.ref))
            if expected != rec.ref and "N" not in rec.ref:
                raise ReferenceMismatch(f"REF mismatch at line {rec.line}", code="E_REF_MISMATCH", details={"line": rec.line})
            npos, nref, nalt = normalize_allele(fetch, rec.pos, rec.ref, alt)
            changed = (npos, nref, nalt) != (rec.pos, rec.ref, alt)
            n_changed += int(changed)
            key = variant_key(assembly, contig, npos, nref, nalt)
            metrics = sample_metrics(rec, sample, i)
            gt = metrics.get("genotype")
            carries = None
            if gt and not metrics["no_call"]:
                carries = (i + 1) in {int(x) for x in re.split(r"[/|]", gt) if x.isdigit()}
            status, reasons, notes = evaluate_technical_filters(rec.filters, rec.qual, metrics, carries, cfg)
            normal = None
            if normal_sample_name:
                nm = sample_metrics(rec, normal_sample_name, i)
                nvaf, ndp = nm.get("vaf"), nm.get("depth")
                evaluable = ndp is not None and ndp >= cfg["normal_min_depth"] and nvaf is not None
                normal = {"sample": normal_sample_name, "depth": ndp, "alt_depth": nm.get("alt_depth"), "vaf": nvaf, "genotype": nm.get("genotype"),
                          "evaluable": bool(evaluable), "alt_detected": bool(evaluable and nvaf >= cfg["normal_vaf_germline_flag"])}
            obs = {
                "depth": metrics["depth"], "ref_depth": metrics["ref_depth"], "alt_depth": metrics["alt_depth"], "vaf": metrics["vaf"],
                "vaf_source": metrics["vaf_source"], "genotype": gt, "no_call": metrics["no_call"], "qual": rec.qual,
                "caller_filters": rec.filters, "filter_status": status, "filter_reasons": reasons, "qc_notes": notes,
                "normal": normal, "multiallelic_site": len(rec.alts) > 1,
            }
            entry = {
                "key": key, "assembly": assembly, "chrom": contig, "pos": npos, "ref": nref, "alt": nalt,
                "variant_class": classify_variant(nref, nalt), "normalization_changed": changed,
                "original": {"chrom": rec.chrom, "pos": rec.pos, "ref": rec.ref, "alt": alt, "alt_index": i, "line": rec.line, "id": rec.id, "n_alts": len(rec.alts)},
                "observation": obs, "duplicate_lines": [],
            }
            if key in variants:
                n_dups += 1
                variants[key]["duplicate_lines"].append(rec.line)
                variants[key]["observation"]["qc_notes"].append("DUPLICATE_RECORD_IGNORED")
                continue
            variants[key] = entry
            order.append(key)
    return {
        "assembly": assembly, "sample": sample, "normal_sample": normal_sample_name,
        "variants": [variants[k] for k in order], "skipped": skipped,
        "counts": {"records": n_records, "variants": len(order), "normalization_changed": n_changed, "duplicates": n_dups, "skipped_alleles": len(skipped)},
        "qc_config": cfg, "header_samples": header.samples,
    }
