"""VCF 4.x reader + validator (plain or gzip/BGZF). Stdlib only.

Design rules: never trust filename/MIME (gzip detected by magic bytes), never silently drop
records (unsupported alleles are reported), never mix builds (see validate_vcf).
"""
from __future__ import annotations

import gzip
import re
import zlib
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, TextIO

from pipeline.adapters.reference import FastaReference, detect_build
from pipeline.schemas.models import Issue, Severity
from pipeline.utils import sha256_file

FIXED_COLS = ["#CHROM", "POS", "ID", "REF", "ALT", "QUAL", "FILTER", "INFO"]
_BASES = re.compile(r"^[ACGTNacgtn]+$")
_SUPPORTED_FORMAT = re.compile(r"^##fileformat=VCFv4\.[0-5]$")
MAX_ISSUES = 200


class VcfFormatError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass
class VcfHeader:
    file_format: str | None = None
    contigs: dict[str, int | None] = field(default_factory=dict)
    info: dict[str, dict[str, str]] = field(default_factory=dict)
    format: dict[str, dict[str, str]] = field(default_factory=dict)
    filters: dict[str, str] = field(default_factory=dict)
    samples: list[str] = field(default_factory=list)
    meta: dict[str, list[str]] = field(default_factory=dict)
    column_line: str | None = None
    n_header_lines: int = 0


@dataclass
class VcfRecord:
    chrom: str
    pos: int
    id: str | None
    ref: str
    alts: list[str]
    qual: float | None
    filters: list[str]
    info: dict[str, Any]
    format_keys: list[str]
    samples: dict[str, dict[str, str]]
    line: int


def open_text(path: str | Path) -> TextIO:
    with open(path, "rb") as fh:
        magic = fh.read(2)
    if magic == b"\x1f\x8b":
        return gzip.open(path, "rt", encoding="utf-8", newline="")  # type: ignore[return-value]
    return open(path, encoding="utf-8", newline="")


def parse_structured(value: str) -> dict[str, str]:
    """Parse the inside of `<ID=x,Number=1,Description="a, b">` honouring quotes."""
    out: dict[str, str] = {}
    key, buf, in_q, in_val = "", [], False, False
    for ch in value + ",":
        if ch == '"':
            in_q = not in_q
            buf.append(ch)
        elif ch == "=" and not in_q and not in_val:
            key, buf, in_val = "".join(buf), [], True
        elif ch == "," and not in_q:
            if in_val:
                out[key] = "".join(buf).strip('"')
            key, buf, in_val = "", [], False
        else:
            buf.append(ch)
    return out


def parse_header_line(h: VcfHeader, line: str) -> None:
    h.n_header_lines += 1
    if line.startswith("##fileformat="):
        h.file_format = line.rstrip("\r\n")
        return
    if not line.startswith("##") or "=" not in line:
        return
    key, _, val = line[2:].rstrip("\r\n").partition("=")
    h.meta.setdefault(key, []).append(val)
    if val.startswith("<") and val.endswith(">"):
        d = parse_structured(val[1:-1])
        if key == "contig" and "ID" in d:
            ln = d.get("length")
            h.contigs[d["ID"]] = int(ln) if ln and ln.isdigit() else None
        elif key == "INFO" and "ID" in d:
            h.info[d["ID"]] = d
        elif key == "FORMAT" and "ID" in d:
            h.format[d["ID"]] = d
        elif key == "FILTER" and "ID" in d:
            h.filters[d["ID"]] = d.get("Description", "")


def parse_info(s: str) -> dict[str, Any]:
    if s in (".", ""):
        return {}
    out: dict[str, Any] = {}
    for item in s.split(";"):
        if not item:
            continue
        k, eq, v = item.partition("=")
        out[k] = v if eq else True
    return out


def parse_record(line: str, header: VcfHeader, lineno: int) -> VcfRecord:
    cols = line.rstrip("\r\n").split("\t")
    n_expected = 9 + len(header.samples) if header.samples else None
    if len(cols) < 8:
        raise VcfFormatError("E_MALFORMED_RECORD", f"expected >=8 tab-separated columns, found {len(cols)}")
    if n_expected is not None and len(cols) != n_expected:
        raise VcfFormatError("E_SAMPLE_COLUMN_COUNT", f"expected {n_expected} columns (header has {len(header.samples)} samples), found {len(cols)}")
    if not header.samples and len(cols) > 8:
        raise VcfFormatError("E_SAMPLE_COLUMN_COUNT", "record has FORMAT/sample columns but header declares no samples")
    chrom, pos_s, vid, ref, alt, qual_s, filt_s, info_s = cols[:8]
    if not chrom:
        raise VcfFormatError("E_MALFORMED_RECORD", "empty CHROM")
    if not pos_s.isdigit() or int(pos_s) < 1:
        raise VcfFormatError("E_BAD_POS", f"POS must be a positive integer, got {pos_s!r}")
    if not _BASES.match(ref):
        raise VcfFormatError("E_BAD_REF", "REF must contain only A/C/G/T/N")
    alts = alt.split(",")
    for a in alts:
        if not (_BASES.match(a) or a in {"*", "."} or (a.startswith("<") and a.endswith(">")) or "[" in a or "]" in a):
            raise VcfFormatError("E_BAD_ALT", f"unsupported ALT allele syntax: {a[:20]!r}")
    try:
        qual = None if qual_s == "." else float(qual_s)
    except ValueError as e:
        raise VcfFormatError("E_BAD_QUAL", f"QUAL not numeric: {qual_s!r}") from e
    filters = [] if filt_s in (".", "") else filt_s.split(";")
    fkeys: list[str] = []
    samples: dict[str, dict[str, str]] = {}
    if len(cols) > 8:
        fkeys = cols[8].split(":")
        for name, raw in zip(header.samples, cols[9:], strict=False):
            vals = raw.split(":")
            samples[name] = dict(zip(fkeys, vals, strict=False))
    return VcfRecord(chrom, int(pos_s), None if vid == "." else vid, ref.upper(), [a.upper() if _BASES.match(a) else a for a in alts], qual, filters, parse_info(info_s), fkeys, samples, lineno)


def read_vcf(path: str | Path) -> tuple[VcfHeader, "RecordStream"]:
    """Parse header eagerly; stream records lazily (raises VcfFormatError on malformed lines)."""
    fh = open_text(path)
    header = VcfHeader()
    first_data: tuple[int, str] | None = None
    lineno = 0
    for line in fh:
        lineno += 1
        if line.startswith("##"):
            parse_header_line(header, line)
        elif line.startswith("#"):
            header.n_header_lines += 1
            header.column_line = line.rstrip("\r\n")
            cols = header.column_line.split("\t")
            if len(cols) > 9:
                header.samples = cols[9:]
            break
        elif line.strip():
            first_data = (lineno, line)
            break

    return header, RecordStream(fh, header, lineno, first_data is not None)


class RecordStream:
    """Closable record iterator: guarantees the file handle is released even if iteration never starts."""

    def __init__(self, fh: TextIO, header: VcfHeader, lineno: int, no_column_line: bool):
        self._fh, self._header, self._line = fh, header, lineno
        if no_column_line or header.column_line is None:
            self.close()

    def __iter__(self) -> Iterator[VcfRecord]:
        return self

    def __next__(self) -> VcfRecord:
        if self._fh.closed:
            raise StopIteration
        try:
            for ln in self._fh:
                self._line += 1
                if ln.strip():
                    return parse_record(ln, self._header, self._line)
        except BaseException:
            self.close()
            raise
        self.close()
        raise StopIteration

    def close(self) -> None:
        self._fh.close()


# ---------------------------------------------------------------- sample metrics
def _num(x: str | None) -> float | None:
    if x is None or x in {".", ""}:
        return None
    try:
        return float(x)
    except ValueError:
        return None


def sample_metrics(rec: VcfRecord, sample: str | None, alt_index: int) -> dict[str, Any]:
    """Depth/VAF for one ALT of one sample. Hierarchy: AD (+DP) > FORMAT AF; never invented."""
    out: dict[str, Any] = {"genotype": None, "depth": None, "ref_depth": None, "alt_depth": None, "vaf": None, "no_call": False, "vaf_source": None}
    if not sample or sample not in rec.samples:
        return out
    s = rec.samples[sample]
    gt = s.get("GT")
    if gt is not None:
        out["genotype"] = gt
        alleles = re.split(r"[/|]", gt)
        if all(a in {".", ""} for a in alleles):
            out["no_call"] = True
    ad_raw = s.get("AD")
    dp = _num(s.get("DP"))
    if ad_raw:
        ad = [_num(x) for x in ad_raw.split(",")]
        if len(ad) > alt_index + 1:
            ref_d, alt_d = ad[0], ad[alt_index + 1]
            total = sum(x for x in ad if x is not None)
            out["ref_depth"] = int(ref_d) if ref_d is not None else None
            out["alt_depth"] = int(alt_d) if alt_d is not None else None
            out["depth"] = int(dp) if dp is not None else (int(total) if total else None)
            if alt_d is not None and total > 0:
                out["vaf"] = alt_d / total
                out["vaf_source"] = "AD"
            return out
    af = s.get("AF")
    if af:
        parts = af.split(",")
        if len(parts) > alt_index:
            out["vaf"] = _num(parts[alt_index])
            out["vaf_source"] = "FORMAT_AF" if out["vaf"] is not None else None
    out["depth"] = int(dp) if dp is not None else None
    return out


# ---------------------------------------------------------------- validation
@dataclass
class ValidationReport:
    ok: bool
    sha256: str
    size_bytes: int
    file_format: str | None
    samples: list[str]
    n_records: int
    n_alt_alleles: int
    n_unsupported_alleles: int
    detected_build: str | None
    declared_build: str | None
    reference_build: str | None
    contig_alias_used: bool
    issues: list[Issue]
    issue_counts: dict[str, int]
    truncated: bool = False
    selected_sample: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d = {k: v for k, v in self.__dict__.items() if k != "issues"}
        d["issues"] = [i.to_dict() for i in self.issues]
        d["status"] = "INVALID" if not self.ok else ("VALID_WITH_WARNINGS" if any(i.severity == Severity.WARNING for i in self.issues) else "VALID")
        return d

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == Severity.ERROR]


class _Collector:
    def __init__(self) -> None:
        self.issues: list[Issue] = []
        self.counts: Counter[str] = Counter()
        self.truncated = False

    def add(self, code: str, sev: str, msg: str, line: int | None = None, **ctx: Any) -> None:
        self.counts[code] += 1
        if len(self.issues) >= MAX_ISSUES:
            self.truncated = True
            return
        self.issues.append(Issue(code, sev, msg, line, ctx))


_BUILD_TOKENS = {"GRCh38": ("grch38", "hg38"), "GRCh37": ("grch37", "hg19", "b37", "hs37")}


def validate_vcf(
    path: str | Path,
    *,
    reference: FastaReference | None = None,
    declared_build: str | None = None,
    vcf_sample_name: str | None = None,
    allow_contig_alias: bool = True,
    max_records: int | None = None,
) -> ValidationReport:
    p = Path(path)
    c = _Collector()
    size = p.stat().st_size if p.exists() else 0
    sha = sha256_file(p) if p.exists() else ""
    header = VcfHeader()
    n_rec = n_alt = n_unsup = 0
    alias_used = False
    selected: str | None = None
    detected: str | None = None
    if size == 0:
        c.add("E_EMPTY_FILE", Severity.ERROR, "file is empty")
        return _finish(c, sha, size, header, 0, 0, 0, None, declared_build, reference, False, None)
    records = None
    try:
        header, records = read_vcf(p)
        if header.file_format is None:
            c.add("E_NO_FILEFORMAT", Severity.ERROR, "missing ##fileformat header line (is this a VCF?)")
        elif not _SUPPORTED_FORMAT.match(header.file_format):
            c.add("E_UNSUPPORTED_VERSION", Severity.ERROR, f"unsupported VCF version: {header.file_format[:40]}; VCF 4.0\u20134.5 required")
        if header.column_line is None:
            c.add("E_NO_COLUMN_LINE", Severity.ERROR, "missing #CHROM column header line")
            return _finish(c, sha, size, header, 0, 0, 0, None, declared_build, reference, False, None)
        if header.column_line.split("\t")[:8] != FIXED_COLS:
            c.add("E_BAD_COLUMNS", Severity.ERROR, "first 8 column names must be #CHROM POS ID REF ALT QUAL FILTER INFO (tab-separated)")
            return _finish(c, sha, size, header, 0, 0, 0, None, declared_build, reference, False, None)
        # --- samples
        if not header.samples:
            c.add("W_NO_SAMPLE_COLUMNS", Severity.WARNING, "VCF has no sample columns: depth/VAF will not be available")
        elif vcf_sample_name:
            if vcf_sample_name not in header.samples:
                c.add("E_SAMPLE_NOT_FOUND", Severity.ERROR, f"requested sample {vcf_sample_name!r} not in VCF header", samples=header.samples)
            else:
                selected = vcf_sample_name
        elif len(header.samples) == 1:
            selected = header.samples[0]
        else:
            c.add("E_SAMPLE_AMBIGUOUS", Severity.ERROR, "VCF has multiple sample columns; specify which column belongs to this sample", samples=header.samples)
        # --- build / contigs
        detected, _votes = detect_build(header.contigs)
        if not header.contigs:
            c.add("W_NO_CONTIG_LINES", Severity.WARNING, "no ##contig lines: build cannot be confirmed from the header (REF alleles are still checked against the reference)")
        ref_hdr = " ".join(header.meta.get("reference", [])).lower()
        if ref_hdr:
            for build, toks in _BUILD_TOKENS.items():
                if any(t in ref_hdr for t in toks) and reference and reference.build in _BUILD_TOKENS and build != reference.build:
                    c.add("W_REFERENCE_HEADER_CONFLICT", Severity.WARNING, f"##reference header mentions {build} but the registered reference is {reference.build}")
        if reference:
            if declared_build and declared_build != reference.build:
                c.add("E_BUILD_DECLARED_MISMATCH", Severity.ERROR, f"sample declares {declared_build} but the selected reference is {reference.build}")
            if detected and reference.build in _BUILD_TOKENS and detected != reference.build:
                c.add("E_BUILD_MISMATCH", Severity.ERROR, f"VCF contig lengths match {detected}, but the selected reference is {reference.build}")
            for name, ln in header.contigs.items():
                rname, aliased = reference.resolve_contig(name, allow_contig_alias)
                if rname is None:
                    c.add("W_CONTIG_NOT_IN_REFERENCE", Severity.WARNING, f"header contig {name!r} is not in the reference")
                    continue
                alias_used = alias_used or aliased
                if ln is not None and ln != reference.length(rname):
                    c.add("E_CONTIG_LENGTH_MISMATCH", Severity.ERROR, f"contig {name}: VCF length {ln} != reference length {reference.length(rname)} (different assembly?)")
        elif declared_build and detected and declared_build != detected:
            c.add("E_BUILD_MISMATCH", Severity.ERROR, f"declared build {declared_build} but VCF contig lengths match {detected}")
        # --- records
        seen_contig_err: set[str] = set()
        for rec in records:
            n_rec += 1
            if max_records and n_rec > max_records:
                c.add("E_TOO_MANY_RECORDS", Severity.ERROR, f"record limit ({max_records}) exceeded")
                break
            for a in rec.alts:
                if _BASES.match(a):
                    n_alt += 1
                    if a == rec.ref:
                        c.add("E_ALT_EQUALS_REF", Severity.ERROR, "ALT equals REF", rec.line)
                else:
                    n_unsup += 1
                    c.add("W_UNSUPPORTED_ALLELE", Severity.WARNING, f"non-small-variant ALT {a[:12]!r} recorded but not processed by the small-variant pipeline", rec.line)
            if reference:
                rname, aliased = reference.resolve_contig(rec.chrom, allow_contig_alias)
                if rname is None:
                    if rec.chrom not in seen_contig_err:
                        seen_contig_err.add(rec.chrom)
                        c.add("E_UNKNOWN_CONTIG", Severity.ERROR, f"contig {rec.chrom!r} is not in the reference", rec.line)
                    continue
                alias_used = alias_used or aliased
                end = rec.pos + len(rec.ref) - 1
                if end > reference.length(rname):
                    c.add("E_POS_OUT_OF_RANGE", Severity.ERROR, f"{rec.chrom}:{rec.pos} extends past contig end", rec.line)
                    continue
                ref_seq = reference.fetch(rname, rec.pos - 1, end)
                if ref_seq != rec.ref.upper() and "N" not in rec.ref.upper():
                    c.add("E_REF_MISMATCH", Severity.ERROR, f"REF allele does not match reference at {rec.chrom}:{rec.pos} (wrong build or unsorted/edited file?)", rec.line)
        if n_rec == 0:
            c.add("W_NO_RECORDS", Severity.WARNING, "VCF contains no variant records")
        if alias_used:
            c.add("W_CONTIG_NAME_ALIASED", Severity.WARNING, "contig names differ from the reference by chr-prefix/MT naming and were mapped; mapping is recorded in provenance")
    except VcfFormatError as e:
        c.add(e.code, Severity.ERROR, str(e), None)
    except (OSError, EOFError, zlib.error, UnicodeDecodeError) as e:
        c.add("E_CORRUPT_FILE", Severity.ERROR, f"file could not be read ({type(e).__name__}); it may be truncated or corrupt")
    finally:
        if records is not None:
            records.close()
    return _finish(c, sha, size, header, n_rec, n_alt, n_unsup, detected, declared_build, reference, alias_used, selected)


def _finish(c: _Collector, sha: str, size: int, header: VcfHeader, n_rec: int, n_alt: int, n_unsup: int, detected: str | None, declared: str | None, reference: FastaReference | None, alias: bool, selected: str | None) -> ValidationReport:
    # `counts` also covers errors beyond the MAX_ISSUES cap, so check both.
    ok = not any(i.severity == Severity.ERROR for i in c.issues) and not any(k.startswith("E_") for k in c.counts)
    return ValidationReport(
        ok=ok, sha256=sha, size_bytes=size, file_format=header.file_format, samples=header.samples, n_records=n_rec,
        n_alt_alleles=n_alt, n_unsupported_alleles=n_unsup, detected_build=detected, declared_build=declared,
        reference_build=reference.build if reference else None, contig_alias_used=alias, issues=c.issues,
        issue_counts=dict(c.counts), truncated=c.truncated, selected_sample=selected,
    )
