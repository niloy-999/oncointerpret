"""Reference genome access and genome-build identification.

Never mix assemblies silently: a VCF's contig lengths must equal the registered reference,
and a declared human build must agree with the build signature detected from contig lengths.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from pipeline.schemas.models import ReferenceError_

# Primary-assembly chromosome lengths (bp). Transcribed from the NCBI/UCSC GRCh38 and GRCh37
# (hg19/b37) assembly reports; cross-check against your own reference .fai (see docs/validation-plan.md).
GRCH38_LENGTHS: dict[str, int] = {
    "1": 248956422, "2": 242193529, "3": 198295559, "4": 190214555, "5": 181538259,
    "6": 170805979, "7": 159345973, "8": 145138636, "9": 138394717, "10": 133797422,
    "11": 135086622, "12": 133275309, "13": 114364328, "14": 107043718, "15": 101991189,
    "16": 90338345, "17": 83257441, "18": 80373285, "19": 58617616, "20": 64444167,
    "21": 46709983, "22": 50818468, "X": 156040895, "Y": 57227415,
}
GRCH37_LENGTHS: dict[str, int] = {
    "1": 249250621, "2": 243199373, "3": 198022430, "4": 191154276, "5": 180915260,
    "6": 171115067, "7": 159138663, "8": 146364022, "9": 141213431, "10": 135534747,
    "11": 135006516, "12": 133851895, "13": 115169878, "14": 107349540, "15": 102531392,
    "16": 90354753, "17": 81195210, "18": 78077248, "19": 59128983, "20": 63025520,
    "21": 48129895, "22": 51304566, "X": 155270560, "Y": 59373566,
}
KNOWN_BUILDS = {"GRCh38": GRCH38_LENGTHS, "GRCh37": GRCH37_LENGTHS}


def short_contig(name: str) -> str:
    """'chr17' -> '17', 'chrM'/'MT' -> 'M' (comparison key only)."""
    n = name[3:] if name.lower().startswith("chr") else name
    return "M" if n.upper() in {"M", "MT"} else n.upper() if n.upper() in {"X", "Y"} else n


def detect_build(contig_lengths: dict[str, int | None]) -> tuple[str | None, dict[str, int]]:
    """Return (build or None, votes). Only contigs with a declared length vote."""
    votes = {b: 0 for b in KNOWN_BUILDS}
    against = {b: 0 for b in KNOWN_BUILDS}
    for name, length in contig_lengths.items():
        if length is None:
            continue
        key = short_contig(name)
        for build, table in KNOWN_BUILDS.items():
            if key in table:
                if table[key] == length:
                    votes[build] += 1
                else:
                    against[build] += 1
    candidates = [b for b in votes if votes[b] > 0 and against[b] == 0]
    if len(candidates) == 1:
        return candidates[0], votes
    return None, votes


@dataclass
class FaiEntry:
    name: str
    length: int
    offset: int
    line_bases: int
    line_width: int


def build_fai(fasta: Path) -> list[FaiEntry]:
    """Create a samtools-compatible .fai index (uncompressed FASTA, uniform line width per contig)."""
    entries: list[FaiEntry] = []
    name = None
    length = offset = line_bases = line_width = 0
    pos = 0
    with open(fasta, "rb") as fh:
        for raw in fh:
            if raw.startswith(b">"):
                if name is not None:
                    entries.append(FaiEntry(name, length, offset, line_bases, line_width))
                name = raw[1:].split()[0].decode("ascii")
                length = 0
                line_bases = line_width = 0
                offset = pos + len(raw)
            else:
                seq = raw.rstrip(b"\r\n")
                if seq:
                    if line_bases == 0:
                        line_bases, line_width = len(seq), len(raw)
                    elif len(seq) > line_bases:
                        raise ReferenceError_(f"non-uniform line width in contig {name}")
                    length += len(seq)
            pos += len(raw)
    if name is not None:
        entries.append(FaiEntry(name, length, offset, line_bases, line_width))
    return entries


class FastaReference:
    """Random-access uncompressed FASTA (+ .fai). `build` is the registered build id."""

    def __init__(self, fasta_path: str | Path, build: str, *, name: str | None = None):
        self.path = Path(fasta_path)
        if not self.path.is_file():
            raise ReferenceError_(f"reference FASTA not found: {self.path.name}", code="REFERENCE_NOT_FOUND")
        if self.path.suffix == ".gz":
            raise ReferenceError_("compressed FASTA is not supported by the built-in reader; provide uncompressed FASTA")
        self.build = build
        self.name = name or self.path.name
        fai = Path(str(self.path) + ".fai")
        entries = self._read_fai(fai) if fai.is_file() else None
        if entries is not None and not self._fai_consistent(entries):
            entries = None  # stale index (FASTA changed): never trust it
        rebuilt = entries is None
        if entries is None:
            entries = build_fai(self.path)
        if rebuilt:
            try:
                fai.write_text("".join(f"{e.name}\t{e.length}\t{e.offset}\t{e.line_bases}\t{e.line_width}\n" for e in entries))
            except OSError:
                pass  # read-only location: keep index in memory
        self._idx = {e.name: e for e in entries}
        self._fh = None

    def _fai_consistent(self, entries: list[FaiEntry]) -> bool:
        if not entries:
            return False
        last = entries[-1]
        if last.line_bases <= 0:
            return False
        n_lines = -(-last.length // last.line_bases)
        end = last.offset + (n_lines - 1) * last.line_width + (last.length - (n_lines - 1) * last.line_bases)
        size = self.path.stat().st_size
        return end <= size <= end + last.line_width - last.line_bases + 1

    @staticmethod
    def _read_fai(fai: Path) -> list[FaiEntry]:
        out = []
        for line in fai.read_text().splitlines():
            p = line.split("\t")
            out.append(FaiEntry(p[0], int(p[1]), int(p[2]), int(p[3]), int(p[4])))
        return out

    @property
    def contigs(self) -> dict[str, int]:
        return {k: v.length for k, v in self._idx.items()}

    def has_contig(self, name: str) -> bool:
        return name in self._idx

    def length(self, contig: str) -> int:
        return self._idx[contig].length

    def resolve_contig(self, name: str, allow_alias: bool = True) -> tuple[str | None, bool]:
        """Return (reference contig name, was_aliased). Only chr-prefix/M-MT aliasing is attempted."""
        if name in self._idx:
            return name, False
        if not allow_alias:
            return None, False
        cands = []
        if name.lower().startswith("chr"):
            cands.append(name[3:])
        else:
            cands.append("chr" + name)
        if short_contig(name) == "M":
            cands += ["chrM", "MT", "M", "chrMT"]
        for c in cands:
            if c in self._idx:
                return c, True
        return None, False

    def fetch(self, contig: str, start0: int, end0: int) -> str:
        """0-based half-open slice, upper-cased."""
        e = self._idx[contig]
        start0 = max(0, start0)
        end0 = min(e.length, end0)
        if end0 <= start0:
            return ""
        if self._fh is None:
            self._fh = open(self.path, "rb")
        first = e.offset + (start0 // e.line_bases) * e.line_width + start0 % e.line_bases
        last = e.offset + ((end0 - 1) // e.line_bases) * e.line_width + (end0 - 1) % e.line_bases
        self._fh.seek(first)
        raw = self._fh.read(last - first + 1)
        return raw.replace(b"\n", b"").replace(b"\r", b"").decode("ascii").upper()

    def close(self) -> None:
        if self._fh:
            self._fh.close()
            self._fh = None

    def __del__(self) -> None:  # pragma: no cover
        try:
            self.close()
        except Exception:
            pass


def env_path(name: str, default: str | None = None) -> str | None:
    return os.environ.get(name, default)
