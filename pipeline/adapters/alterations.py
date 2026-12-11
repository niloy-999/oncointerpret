"""Import adapters for non-small-variant alterations (CNV segments, fusions).

These are IMPORTS of external caller output: every record carries the caller name/version and an explicit statement that the alteration was
NOT detected by this small-variant pipeline. Unsupported kinds (e.g. structural variants) fail safely with UnsupportedAlterationType.
Status: adapters + tests only; not yet wired into pipeline stages, database or UI (see docs/feature-matrix.md).
"""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from pipeline.schemas.models import PipelineError, SourceFormatError
from pipeline.utils import sha256_file, utcnow_iso

IMPORT_NOTE = "Imported from an external tool; not detected or validated by the OncoInterpret small-variant pipeline."


class UnsupportedAlterationType(PipelineError):
    code = "UNSUPPORTED_ALTERATION_TYPE"


def _read(path: Path, required: list[str]) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as fh:
        rd = csv.DictReader(fh, delimiter="\t")
        miss = [c for c in required if c not in (rd.fieldnames or [])]
        if miss:
            raise SourceFormatError(f"{path.name}: missing required columns {miss}", details={"missing": miss})
        return list(rd)


def _provenance(path: Path, rows: list[dict[str, str]], assembly: str, kind: str) -> dict[str, Any]:
    callers = {(r["caller"], r["caller_version"]) for r in rows}
    if len(callers) != 1 or any(not c or not v for c, v in callers):
        raise SourceFormatError("every row must name the same caller and caller_version (provenance is mandatory)")
    caller, ver = next(iter(callers))
    return {"kind": kind, "caller": caller, "caller_version": ver, "assembly": assembly, "source_sha256": sha256_file(path), "imported_at": utcnow_iso(), "note": IMPORT_NOTE}


def _num(v: str, field: str, line: int) -> float:
    try:
        return float(v)
    except ValueError as e:
        raise SourceFormatError(f"line {line}: {field} is not numeric") from e


def import_cnv_segments(path: str | Path, *, assembly: str) -> dict[str, Any]:
    """Segment table: chrom, start, end, caller, caller_version, and copy_number and/or log2_ratio. 1-based inclusive coordinates."""
    p = Path(path)
    rows = _read(p, ["chrom", "start", "end", "caller", "caller_version"])
    out = []
    for i, r in enumerate(rows, start=2):
        s, e = int(_num(r["start"], "start", i)), int(_num(r["end"], "end", i))
        if s < 1 or e < s:
            raise SourceFormatError(f"line {i}: invalid interval {s}-{e}")
        cn, l2 = (r.get("copy_number") or "").strip(), (r.get("log2_ratio") or "").strip()
        if not cn and not l2:
            raise SourceFormatError(f"line {i}: provide copy_number and/or log2_ratio (a call is never inferred)")
        out.append({"chrom": r["chrom"], "start": s, "end": e, "copy_number": _num(cn, "copy_number", i) if cn else None, "log2_ratio": _num(l2, "log2_ratio", i) if l2 else None})
    return {"provenance": _provenance(p, rows, assembly, "CNV"), "records": out, "n_records": len(out)}


def import_fusions(path: str | Path, *, assembly: str) -> dict[str, Any]:
    """Fusion table: gene_a, gene_b, caller, caller_version (optional: breakpoint_a, breakpoint_b, supporting_reads, frame)."""
    p = Path(path)
    rows = _read(p, ["gene_a", "gene_b", "caller", "caller_version"])
    out = []
    for i, r in enumerate(rows, start=2):
        if not r["gene_a"].strip() or not r["gene_b"].strip():
            raise SourceFormatError(f"line {i}: both fusion partner genes are required")
        sr = (r.get("supporting_reads") or "").strip()
        out.append({"gene_a": r["gene_a"].strip(), "gene_b": r["gene_b"].strip(), "breakpoint_a": (r.get("breakpoint_a") or None), "breakpoint_b": (r.get("breakpoint_b") or None),
                    "supporting_reads": int(_num(sr, "supporting_reads", i)) if sr else None, "frame": (r.get("frame") or None)})
    return {"provenance": _provenance(p, rows, assembly, "FUSION"), "records": out, "n_records": len(out)}


IMPORTERS = {"CNV": import_cnv_segments, "FUSION": import_fusions}


def import_alterations(path: str | Path, kind: str, *, assembly: str) -> dict[str, Any]:
    fn = IMPORTERS.get(kind.upper())
    if fn is None:
        raise UnsupportedAlterationType(f"importing {kind!r} is not supported (supported: {sorted(IMPORTERS)}); structural variants need a dedicated, validated adapter")
    return fn(path, assembly=assembly)
