"""Annotation providers.

* GeneModelAnnotator - offline REFERENCE implementation (GFF3 + FASTA). Used for the synthetic demo and tests and
  usable with a real GFF3/FASTA pair. It is NOT a replacement for Ensembl VEP (see docs/pipeline-methods.md for the
  exact scope and limitations: no regulatory/NMD/UTR-indel HGVS, c. for indels only inside a single CDS segment).
* VepAnnotator - adapter that runs a pinned Ensembl VEP and parses its --vcf output (CSQ).
"""
from __future__ import annotations

import re
import shutil
import subprocess
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from pipeline.adapters.reference import FastaReference
from pipeline.adapters.vcf import parse_structured
from pipeline.schemas.models import PipelineError
from pipeline.utils import sha256_file

ANNOTATOR_NAME = "oncointerpret-genemodel"
ANNOTATOR_VERSION = "1.0.0"

_BASES = "TCAG"
_AAS = "FFLLSSSSYY**CC*WLLLLPPPPHHQQRRRRIIIMTTTTNNKKSSRRVVVVAAAADDEEGGGG"
CODON_TABLE = {a + b + c: _AAS[i] for i, (a, b, c) in enumerate((x, y, z) for x in _BASES for y in _BASES for z in _BASES)}
AA3 = {"A": "Ala", "R": "Arg", "N": "Asn", "D": "Asp", "C": "Cys", "Q": "Gln", "E": "Glu", "G": "Gly", "H": "His", "I": "Ile",
       "L": "Leu", "K": "Lys", "M": "Met", "F": "Phe", "P": "Pro", "S": "Ser", "T": "Thr", "W": "Trp", "Y": "Tyr", "V": "Val", "*": "Ter", "X": "Xaa"}
_COMP = str.maketrans("ACGTNacgtn", "TGCANtgcan")

# Ensembl/SO severity order (subset supported here) and impact classes
SEVERITY_ORDER = [
    "transcript_ablation", "splice_acceptor_variant", "splice_donor_variant", "stop_gained", "frameshift_variant", "stop_lost",
    "start_lost", "inframe_insertion", "inframe_deletion", "missense_variant", "protein_altering_variant", "splice_region_variant",
    "start_retained_variant", "stop_retained_variant", "synonymous_variant", "coding_sequence_variant", "5_prime_UTR_variant",
    "3_prime_UTR_variant", "non_coding_transcript_exon_variant", "intron_variant", "upstream_gene_variant", "downstream_gene_variant",
    "intergenic_variant",
]
SEV_RANK = {c: i for i, c in enumerate(SEVERITY_ORDER)}
IMPACT = {
    **{c: "HIGH" for c in ["transcript_ablation", "splice_acceptor_variant", "splice_donor_variant", "stop_gained", "frameshift_variant", "stop_lost", "start_lost"]},
    **{c: "MODERATE" for c in ["inframe_insertion", "inframe_deletion", "missense_variant", "protein_altering_variant"]},
    **{c: "LOW" for c in ["splice_region_variant", "start_retained_variant", "stop_retained_variant", "synonymous_variant"]},
}
UPDOWN = 5000


def impact_of(cons: str) -> str:
    return IMPACT.get(cons, "MODIFIER")


def revcomp(s: str) -> str:
    return s.translate(_COMP)[::-1]


def translate(cds: str) -> str:
    out = []
    for i in range(0, len(cds) - len(cds) % 3, 3):
        out.append(CODON_TABLE.get(cds[i:i + 3], "X"))
        if out[-1] == "*":
            break
    return "".join(out)


# ---------------------------------------------------------------- GFF3 model
@dataclass
class Transcript:
    id: str
    gene_id: str
    symbol: str
    biotype: str
    contig: str
    strand: str
    start: int
    end: int
    exons: list[tuple[int, int]] = field(default_factory=list)
    cds: list[tuple[int, int]] = field(default_factory=list)
    canonical: bool = False
    mane: bool = False

    @property
    def tx_exons(self) -> list[tuple[int, int]]:
        return self.exons if self.strand == "+" else self.exons[::-1]

    @property
    def tx_cds(self) -> list[tuple[int, int]]:
        return self.cds if self.strand == "+" else self.cds[::-1]

    @property
    def cds_len(self) -> int:
        return sum(e - s + 1 for s, e in self.cds)


def _attrs(s: str) -> dict[str, str]:
    out = {}
    for part in s.strip().split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = unquote(v.strip())
    return out


def _strip(i: str) -> str:
    return i.split(":", 1)[1] if ":" in i else i


def parse_gff3(path: str | Path) -> list[Transcript]:
    genes: dict[str, dict[str, str]] = {}
    tx: dict[str, Transcript] = {}
    pending: list[tuple[str, str, int, int, str]] = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("#") or not line.strip():
                continue
            c = line.rstrip("\n").split("\t")
            if len(c) < 9:
                continue
            contig, _src, typ, s, e, _sc, strand, _ph, at = c[:9]
            a = _attrs(at)
            if typ in {"gene", "ncRNA_gene", "pseudogene"}:
                genes[_strip(a.get("ID", ""))] = a
            elif typ in {"mRNA", "transcript", "lnc_RNA", "ncRNA"}:
                tid = _strip(a.get("ID", ""))
                tags = (a.get("tag", "") + "," + a.get("tags", "")).lower()
                tx[tid] = Transcript(tid, _strip(a.get("Parent", "")), a.get("Name", ""), a.get("biotype", a.get("transcript_biotype", "")), contig, strand, int(s), int(e),
                                     canonical="canonical" in tags or a.get("canonical", "").lower() == "true", mane="mane_select" in tags)
            elif typ in {"exon", "CDS"}:
                for par in a.get("Parent", "").split(","):
                    pending.append((_strip(par), typ, int(s), int(e), contig))
    for tid, typ, s, e, _ in pending:
        if tid in tx:
            (tx[tid].exons if typ == "exon" else tx[tid].cds).append((s, e))
    out = []
    for t in tx.values():
        t.exons.sort()
        t.cds.sort()
        g = genes.get(t.gene_id, {})
        t.symbol = g.get("Name") or g.get("gene_name") or t.symbol or t.gene_id
        t.biotype = t.biotype or g.get("biotype", g.get("gene_biotype", ""))
        if t.exons:
            out.append(t)
    # fallback canonical = longest CDS per gene when the model carries no canonical tags
    by_gene: dict[str, list[Transcript]] = defaultdict(list)
    for t in out:
        by_gene[t.gene_id].append(t)
    for ts in by_gene.values():
        if not any(t.canonical or t.mane for t in ts):
            max(ts, key=lambda t: (t.cds_len, sum(e - s for s, e in t.exons))).canonical = True
    return out


# ---------------------------------------------------------------- coordinate helpers
class TxModel:
    """Per-transcript coordinate machinery (genomic <-> CDS/transcript)."""

    def __init__(self, t: Transcript, ref: FastaReference):
        self.t = t
        self.ref = ref
        self.plus = t.strand == "+"
        # fetch returns plus-strand bases; for '-' strand reverse-complement the ascending concatenation
        plus_parts = "".join(ref.fetch(t.contig, s - 1, e) for s, e in t.cds)  # ascending
        self.cds_seq = plus_parts if self.plus else revcomp(plus_parts)
        self.tx_len_before_cds = 0
        self._cds_cum: list[tuple[int, int, int]] = []  # (s, e, cds_offset_before) in tx order
        off = 0
        for s, e in t.tx_cds:
            self._cds_cum.append((s, e, off))
            off += e - s + 1
        self._exon_cum: list[tuple[int, int, int]] = []
        off = 0
        for s, e in t.tx_exons:
            self._exon_cum.append((s, e, off))
            off += e - s + 1
        self.tx_total = off

    @property
    def coding(self) -> bool:
        return bool(self.t.cds)

    def cds_pos(self, g: int) -> int | None:
        for s, e, off in self._cds_cum:
            if s <= g <= e:
                return off + ((g - s) if self.plus else (e - g)) + 1
        return None

    def cds_segment(self, g: int) -> int | None:
        for i, (s, e, _o) in enumerate(self._cds_cum):
            if s <= g <= e:
                return i
        return None

    def exon_index(self, g: int) -> int | None:
        for i, (s, e, _o) in enumerate(self._exon_cum):
            if s <= g <= e:
                return i
        return None

    def tx_pos(self, g: int) -> int | None:
        i = self.exon_index(g)
        if i is None:
            return None
        s, e, off = self._exon_cum[i]
        return off + ((g - s) if self.plus else (e - g)) + 1

    def cds_bounds_tx(self) -> tuple[int, int]:
        """1-based transcript positions of first and last CDS base."""
        first_g = self.t.cds[0][0] if self.plus else self.t.cds[-1][1]
        last_g = self.t.cds[-1][1] if self.plus else self.t.cds[0][0]
        return self.tx_pos(first_g) or 0, self.tx_pos(last_g) or 0

    def intron_info(self, g: int) -> tuple[int, int, str] | None:
        """For an intronic base: (intron_number, distance_to_nearest_exon_edge, 'donor'|'acceptor') in tx orientation."""
        ex = self.t.tx_exons
        for i in range(len(ex) - 1):
            a, b = ex[i], ex[i + 1]
            lo, hi = (a[1], b[0]) if self.plus else (b[1], a[0])
            if lo < g < hi:
                d_donor = (g - a[1]) if self.plus else (a[0] - g)
                d_acc = (b[0] - g) if self.plus else (g - b[1])
                return (i + 1, d_donor, "donor") if d_donor <= d_acc else (i + 1, d_acc, "acceptor")
        return None

    def intron_dists(self, g: int) -> tuple[int, int, int] | None:
        ex = self.t.tx_exons
        for i in range(len(ex) - 1):
            a, b = ex[i], ex[i + 1]
            lo, hi = (a[1], b[0]) if self.plus else (b[1], a[0])
            if lo < g < hi:
                d_donor = (g - a[1]) if self.plus else (a[0] - g)
                d_acc = (b[0] - g) if self.plus else (g - b[1])
                return i + 1, d_donor, d_acc
        return None


# ---------------------------------------------------------------- HGVS helpers
def _c_pos_noncoding(m: TxModel, g: int) -> str | None:
    """c.-N / c.*N / c.N+d / c.N-d for a single base (SNV only)."""
    first, last = m.cds_bounds_tx()

    def exonic(tp: int) -> str:
        if tp < first:
            return f"-{first - tp}"
        if tp > last:
            return f"*{tp - last}"
        return str(tp - first + 1)

    tp = m.tx_pos(g)
    if tp is not None:
        return exonic(tp)
    di = m.intron_dists(g)
    if di is None:
        return None
    n, d_donor, d_acc = di
    ex = m.t.tx_exons
    if d_donor <= d_acc:
        anchor_g = ex[n - 1][1] if m.plus else ex[n - 1][0]
        base = m.tx_pos(anchor_g)
        return f"{exonic(base)}+{d_donor}"
    anchor_g = ex[n][0] if m.plus else ex[n][1]
    base = m.tx_pos(anchor_g)
    return f"{exonic(base)}-{d_acc}"


def _aa3(seq: str) -> str:
    return "".join(AA3.get(a, "Xaa") for a in seq)


def _protein_diff(ref_p: str, alt_p: str) -> tuple[int, int, int]:
    """Return (prefix, ref_mid_len, alt_mid_len) using 3'-most placement (suffix first)."""
    suf = 0
    while suf < min(len(ref_p), len(alt_p)) and ref_p[-1 - suf] == alt_p[-1 - suf]:
        suf += 1
    pre = 0
    lim = min(len(ref_p), len(alt_p)) - suf
    while pre < lim and ref_p[pre] == alt_p[pre]:
        pre += 1
    return pre, len(ref_p) - suf - pre, len(alt_p) - suf - pre


class GeneModelAnnotator:
    """Offline reference annotator. `annotate_variants` returns {variant_key: [annotation, ...]}."""

    name = ANNOTATOR_NAME
    version = ANNOTATOR_VERSION

    def __init__(self, gff3_path: str | Path, reference: FastaReference):
        self.gff3_path = Path(gff3_path)
        self.ref = reference
        self.transcripts = parse_gff3(self.gff3_path)
        self.models: dict[str, TxModel] = {}
        self._bins: dict[tuple[str, int], list[Transcript]] = defaultdict(list)
        for t in self.transcripts:
            for b in range((t.start - UPDOWN) // 100000, (t.end + UPDOWN) // 100000 + 1):
                self._bins[(t.contig, b)].append(t)

    def describe(self) -> dict[str, Any]:
        return {"tool": self.name, "tool_version": self.version, "model": self.gff3_path.name, "model_sha256": sha256_file(self.gff3_path),
                "n_transcripts": len(self.transcripts), "assembly": self.ref.build}

    def _model(self, t: Transcript) -> TxModel:
        if t.id not in self.models:
            self.models[t.id] = TxModel(t, self.ref)
        return self.models[t.id]

    def _candidates(self, contig: str, a: int, b: int) -> list[Transcript]:
        seen: dict[str, Transcript] = {}
        for bn in range((a - UPDOWN) // 100000, (b + UPDOWN) // 100000 + 1):
            for t in self._bins.get((contig, bn), []):
                if t.start - UPDOWN <= b and t.end + UPDOWN >= a:
                    seen[t.id] = t
        return list(seen.values())

    def annotate_variants(self, variants: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
        return {v["key"]: self.annotate_one(v["chrom"], v["pos"], v["ref"], v["alt"]) for v in variants}

    # ------------------------------------------------------------ core
    def annotate_one(self, chrom: str, pos: int, ref: str, alt: str) -> list[dict[str, Any]]:
        a, b, ins_flank = pos, pos + len(ref) - 1, False
        vtype = "SUB"
        r, al, p0 = ref, alt, pos
        if len(r) != len(al) and r[0] == al[0]:  # VCF-style anchored indel
            r, al, p0 = r[1:], al[1:], pos + 1
        if not r:
            vtype, a, b, ins_flank = "INS", pos, pos + 1, True
        elif not al:
            vtype, a, b = "DEL", p0, p0 + len(r) - 1
        else:
            a, b = p0, p0 + len(r) - 1
        out = []
        for t in self._candidates(chrom, a, b):
            out.append(self._annotate_tx(self._model(t), vtype, a, b, r, al, pos, ins_flank))
        if not out:
            out.append(self._intergenic())
        out.sort(key=lambda x: (not x["canonical"], SEV_RANK.get(x["most_severe"], 99), x["transcript_id"] or ""))
        return out

    def _base_ann(self, m: TxModel | None) -> dict[str, Any]:
        t = m.t if m else None
        return {"gene_symbol": t.symbol if t else None, "gene_id": t.gene_id if t else None, "transcript_id": t.id if t else None,
                "biotype": t.biotype if t else None, "canonical": bool(t and t.canonical), "mane_select": bool(t and t.mane), "strand": t.strand if t else None,
                "consequence": "intergenic_variant", "consequences": ["intergenic_variant"], "most_severe": "intergenic_variant", "impact": "MODIFIER",
                "hgvs_c": None, "hgvs_p": None, "protein_position": None, "amino_acids": None, "codons": None, "exon": None, "intron": None,
                "annotation_source": ANNOTATOR_NAME, "annotation_version": ANNOTATOR_VERSION, "notes": []}

    def _intergenic(self) -> dict[str, Any]:
        return self._base_ann(None)

    @staticmethod
    def _finalize(ann: dict[str, Any], cons: list[str]) -> dict[str, Any]:
        cons = sorted(set(cons), key=lambda c: SEV_RANK.get(c, 99))
        ann.update(consequences=cons, consequence="&".join(cons), most_severe=cons[0], impact=impact_of(cons[0]))
        return ann

    def _annotate_tx(self, m: TxModel, vtype: str, a: int, b: int, ref: str, alt: str, pos: int, ins_flank: bool) -> dict[str, Any]:
        t = m.t
        ann = self._base_ann(m)
        # upstream / downstream (outside transcript span)
        if b < t.start or a > t.end:
            up = (b < t.start) if m.plus else (a > t.end)
            dist = (t.start - b) if b < t.start else (a - t.end)
            ann["notes"].append(f"distance={dist}")
            return self._finalize(ann, ["upstream_gene_variant" if up else "downstream_gene_variant"] if dist <= UPDOWN else ["intergenic_variant"])
        probe = [pos, pos + 1] if ins_flank else list(range(a, b + 1))
        # Coding path: everything inside ONE coding segment
        if m.coding:
            segs = {m.cds_segment(g) for g in probe}
            if len(segs) == 1 and None not in segs:
                return self._coding(m, ann, vtype, a, b, ref, alt, pos)
        return self._noncoding_or_boundary(m, ann, vtype, probe, ref, alt, a, b)

    # ------------------------------------------------------------ non-coding / boundary
    def _noncoding_or_boundary(self, m: TxModel, ann: dict[str, Any], vtype: str, probe: list[int], ref: str, alt: str, a: int, b: int) -> dict[str, Any]:
        t = m.t
        cons: list[str] = []
        touches_cds = False
        first, last = (m.cds_bounds_tx() if m.coding else (0, 0))
        n_exons = len(t.exons)
        for g in probe[:200]:
            ei = m.exon_index(g)
            if ei is not None:
                if m.coding and m.cds_segment(g) is not None:
                    touches_cds = True
                elif m.coding:
                    tp = m.tx_pos(g) or 0
                    cons.append("5_prime_UTR_variant" if tp < first else "3_prime_UTR_variant")
                else:
                    cons.append("non_coding_transcript_exon_variant")
                # exon-side splice region: within 3 bases of an exon edge that borders an intron
                s, e, _o = m._exon_cum[ei]
                d_start, d_end = g - s, e - g
                lo_edge = (ei > 0) if m.plus else (ei < n_exons - 1)
                hi_edge = (ei < n_exons - 1) if m.plus else (ei > 0)
                if (lo_edge and d_start < 3) or (hi_edge and d_end < 3):
                    cons.append("splice_region_variant")
                ann["exon"] = f"{ei + 1}/{n_exons}"
            else:
                di = m.intron_dists(g)
                if di is None:
                    continue
                n, d_donor, d_acc = di
                cons.append("intron_variant")
                ann["intron"] = f"{n}/{n_exons - 1}"
                if d_donor <= 2 and d_donor <= d_acc:
                    cons.append("splice_donor_variant")
                elif d_acc <= 2:
                    cons.append("splice_acceptor_variant")
                elif min(d_donor, d_acc) <= 8:
                    cons.append("splice_region_variant")
        if touches_cds:
            cons.append("coding_sequence_variant")
            ann["notes"].append("variant spans a CDS boundary: protein consequence not computed")
        if not cons:
            cons = ["intergenic_variant"]
        # HGVS c. only for single-base substitutions outside CDS
        if vtype == "SUB" and len(ref) == 1 and len(alt) == 1 and m.coding and not touches_cds:
            cp = _c_pos_noncoding(m, probe[0])
            if cp is not None:
                r_tx, a_tx = (ref, alt) if m.plus else (revcomp(ref), revcomp(alt))
                ann["hgvs_c"] = f"c.{cp}{r_tx}>{a_tx}"
        elif not (vtype == "SUB" and len(ref) == 1):
            ann["notes"].append("HGVS c. not computed for this non-coding/boundary variant type")
        return self._finalize(ann, cons)

    # ------------------------------------------------------------ coding
    def _coding(self, m: TxModel, ann: dict[str, Any], vtype: str, a: int, b: int, ref: str, alt: str, pos: int) -> dict[str, Any]:
        t = m.t
        cds = m.cds_seq
        if len(cds) % 3:
            ann["notes"].append("CDS length is not a multiple of 3 (partial CDS?); protein consequence may be unreliable")
        ei = m.exon_index(a if vtype != "INS" else pos)
        ann["exon"] = f"{(ei or 0) + 1}/{len(t.exons)}" if ei is not None else None
        ref_tx = ref if m.plus else revcomp(ref)
        alt_tx = alt if m.plus else revcomp(alt)
        if vtype == "INS":
            ins0 = min(m.cds_pos(pos) or 0, m.cds_pos(pos + 1) or 0)
            lo0 = hi0 = ins0
        else:
            ca, cb = m.cds_pos(a), m.cds_pos(b)
            assert ca is not None and cb is not None  # noqa: S101
            lo0, hi0 = min(ca, cb) - 1, max(ca, cb)
            if cds[lo0:hi0] != ref_tx:
                raise PipelineError("reference/gene-model mismatch while annotating", code="ANNOTATION_REF_MISMATCH")
        new_cds = cds[:lo0] + alt_tx + cds[hi0:]
        ref_p, alt_p = translate(cds), translate(new_cds)
        delta = len(alt_tx) - (hi0 - lo0)
        cons: list[str] = []
        aa_pos = lo0 // 3 + 1
        hgvs_p: str | None = None
        if delta == 0:
            c_first, c_last = lo0 // 3, (hi0 - 1) // 3
            changes = [(i, ref_p[i] if i < len(ref_p) else "?", alt_p[i] if i < len(alt_p) else "?") for i in range(c_first, c_last + 1)]
            ann["codons"] = self._codon_mark(cds, new_cds, c_first, c_last)
            diff = [(i, r_, a_) for i, r_, a_ in changes if r_ != a_]
            if not diff:
                cons.append("start_retained_variant" if c_first == 0 and ref_p[:1] == "M" else "stop_retained_variant" if ref_p[c_first:c_first + 1] == "*" else "synonymous_variant")
                i = c_first
                hgvs_p = f"p.{AA3.get(ref_p[i], 'Xaa')}{i + 1}=" if i < len(ref_p) else None
            else:
                i0, r0, a0 = diff[0]
                if i0 == 0 and r0 == "M":
                    cons.append("start_lost")
                    hgvs_p = "p.Met1?"
                elif any(a_ == "*" and r_ != "*" for _, r_, a_ in diff):
                    cons.append("stop_gained")
                    j, rj, _ = next(d for d in diff if d[2] == "*")
                    hgvs_p = f"p.{AA3.get(rj, 'Xaa')}{j + 1}Ter"
                elif any(r_ == "*" and a_ != "*" for _, r_, a_ in diff):
                    cons.append("stop_lost")
                    j, _, aj = next(d for d in diff if d[1] == "*")
                    hgvs_p = f"p.Ter{j + 1}{AA3.get(aj, 'Xaa')}extTer?"
                else:
                    cons.append("missense_variant")
                    if len(diff) == 1:
                        hgvs_p = f"p.{AA3.get(r0, 'Xaa')}{i0 + 1}{AA3.get(a0, 'Xaa')}"
                    else:
                        first_i, last_i = diff[0][0], diff[-1][0]
                        hgvs_p = f"p.{AA3.get(ref_p[first_i], 'Xaa')}{first_i + 1}_{AA3.get(ref_p[last_i], 'Xaa')}{last_i + 1}delins{_aa3(alt_p[first_i:last_i + 1])}"
                aa_pos = diff[0][0] + 1
                ann["amino_acids"] = "/".join([ref_p[diff[0][0]], alt_p[diff[0][0]]]) if len(diff) == 1 else None
            ann["protein_position"] = aa_pos
            ann["hgvs_c"] = self._hgvs_c_sub(cds, lo0, hi0, alt_tx)
        else:
            ann["hgvs_c"] = self._hgvs_c_indel(cds, lo0, hi0, alt_tx)
            first_diff = next((i for i in range(min(len(ref_p), len(alt_p))) if ref_p[i] != alt_p[i]), min(len(ref_p), len(alt_p)))
            if delta % 3:
                cons.append("frameshift_variant")
                if first_diff == 0 and ref_p[:1] == "M":
                    cons.append("start_lost")
                if first_diff < len(ref_p) and first_diff < len(alt_p):
                    stop_at = alt_p.find("*", first_diff)
                    base = f"p.{AA3.get(ref_p[first_diff], 'Xaa')}{first_diff + 1}{AA3.get(alt_p[first_diff], 'Xaa')}fs"
                    hgvs_p = f"{base}Ter{stop_at - first_diff + 1}" if stop_at >= 0 and alt_p[first_diff] != "*" else (f"p.{AA3.get(ref_p[first_diff], 'Xaa')}{first_diff + 1}Ter" if alt_p[first_diff] == "*" else f"{base}")
                    if alt_p[first_diff] == "*":
                        cons.append("stop_gained")
                else:
                    hgvs_p = f"p.{AA3.get(ref_p[-1:], 'Xaa')}{len(ref_p)}fs"
                aa_pos = first_diff + 1
            else:
                cons.append("inframe_insertion" if delta > 0 else "inframe_deletion")
                if first_diff == 0 and ref_p[:1] == "M" and alt_p[:1] != "M":
                    cons.append("start_lost")
                # a stop codon should be found at the reference stop index shifted by the in-frame length change
                exp_stop = ref_p.find("*") + delta // 3
                alt_stop = alt_p.find("*")
                if alt_stop < 0 or alt_stop > exp_stop:
                    cons.append("stop_lost")
                elif alt_stop < exp_stop:
                    cons.append("stop_gained")
                pre, rl, al_ = _protein_diff(ref_p, alt_p)
                hgvs_p = self._hgvs_p_inframe(ref_p, alt_p, pre, rl, al_)
                aa_pos = pre + 1
            ann["protein_position"] = aa_pos
        ann["hgvs_p"] = hgvs_p
        # splice-region adjacency for coding exon bases within 3 bp of an exon edge
        for g in {a, b}:
            ei = m.exon_index(g)
            if ei is not None:
                s, e, _o = m._exon_cum[ei]
                n_ex = len(t.exons)
                lo_edge = (ei > 0) if m.plus else (ei < n_ex - 1)
                hi_edge = (ei < n_ex - 1) if m.plus else (ei > 0)
                if (lo_edge and g - s < 3) or (hi_edge and e - g < 3):
                    cons.append("splice_region_variant")
        return self._finalize(ann, cons)

    @staticmethod
    def _codon_mark(ref_cds: str, alt_cds: str, c0: int, c1: int) -> str:
        r = ref_cds[c0 * 3:(c1 + 1) * 3]
        a = alt_cds[c0 * 3:(c1 + 1) * 3]
        if len(r) != len(a):
            return f"{r}/{a}"
        rm = "".join(x.upper() if x != y else x.lower() for x, y in zip(r, a, strict=False))
        am = "".join(y.upper() if x != y else y.lower() for x, y in zip(r, a, strict=False))
        return f"{rm}/{am}"

    @staticmethod
    def _hgvs_c_sub(cds: str, lo0: int, hi0: int, alt_tx: str) -> str:
        if hi0 - lo0 == 1:
            return f"c.{lo0 + 1}{cds[lo0]}>{alt_tx}"
        return f"c.{lo0 + 1}_{hi0}delins{alt_tx}"

    @staticmethod
    def _hgvs_c_indel(cds: str, lo0: int, hi0: int, alt_tx: str) -> str:
        """HGVS c. with the 3' rule applied in transcript orientation."""
        n_del = hi0 - lo0
        if n_del == 0:  # insertion between lo0 and lo0+1 (1-based coords lo0, lo0+1)
            ins, i0 = alt_tx, lo0
            while i0 < len(cds) and ins[0] == cds[i0]:
                ins, i0 = ins[1:] + ins[0], i0 + 1
            L = len(ins)
            if i0 >= L and cds[i0 - L:i0] == ins:
                return f"c.{i0}dup" if L == 1 else f"c.{i0 - L + 1}_{i0}dup"
            return f"c.{i0}_{i0 + 1}ins{ins}"
        if not alt_tx:
            lo, hi = lo0, hi0
            while hi < len(cds) and cds[lo] == cds[hi]:
                lo, hi = lo + 1, hi + 1
            return f"c.{lo + 1}del" if hi - lo == 1 else f"c.{lo + 1}_{hi}del"
        return f"c.{lo0 + 1}delins{alt_tx}" if n_del == 1 else f"c.{lo0 + 1}_{hi0}delins{alt_tx}"

    @staticmethod
    def _hgvs_p_inframe(ref_p: str, alt_p: str, pre: int, rl: int, al_: int) -> str:
        if rl == 0 and al_ > 0:  # insertion
            ins = alt_p[pre:pre + al_]
            if pre >= al_ and ref_p[pre - al_:pre] == ins:
                s = pre - al_ + 1
                return f"p.{AA3.get(ref_p[s - 1], 'Xaa')}{s}dup" if al_ == 1 else f"p.{AA3.get(ref_p[s - 1], 'Xaa')}{s}_{AA3.get(ref_p[pre - 1], 'Xaa')}{pre}dup"
            return f"p.{AA3.get(ref_p[pre - 1], 'Xaa')}{pre}_{AA3.get(ref_p[pre], 'Xaa')}{pre + 1}ins{_aa3(ins)}"
        if al_ == 0 and rl > 0:  # deletion
            if rl == 1:
                return f"p.{AA3.get(ref_p[pre], 'Xaa')}{pre + 1}del"
            return f"p.{AA3.get(ref_p[pre], 'Xaa')}{pre + 1}_{AA3.get(ref_p[pre + rl - 1], 'Xaa')}{pre + rl}del"
        rng = f"{AA3.get(ref_p[pre], 'Xaa')}{pre + 1}" if rl == 1 else f"{AA3.get(ref_p[pre], 'Xaa')}{pre + 1}_{AA3.get(ref_p[pre + rl - 1], 'Xaa')}{pre + rl}"
        return f"p.{rng}delins{_aa3(alt_p[pre:pre + al_])}"


# ---------------------------------------------------------------- VEP adapter
class AnnotatorUnavailable(PipelineError):
    code = "ANNOTATOR_UNAVAILABLE"


class VepAnnotator:
    """Runs a pinned Ensembl VEP (offline cache) on a sites-only VCF and parses CSQ. Not executed in the build sandbox."""

    name = "ensembl-vep"

    def __init__(self, *, cmd: str = "vep", cache_dir: str, cache_version: str, assembly: str, fasta: str | None = None,
                 species: str = "homo_sapiens", fork: int = 1, extra_args: tuple[str, ...] = (), timeout: int = 7200):
        self.cmd, self.cache_dir, self.cache_version, self.assembly = cmd, cache_dir, cache_version, assembly
        self.fasta, self.species, self.fork, self.extra_args, self.timeout = fasta, species, fork, tuple(extra_args), timeout
        self.version = "unknown"

    def build_command(self, in_vcf: str, out_vcf: str, exe: str | None = None) -> list[str]:
        cmd = [exe or self.cmd, "--input_file", in_vcf, "--output_file", out_vcf, "--format", "vcf", "--vcf", "--offline", "--cache",
               "--dir_cache", self.cache_dir, "--cache_version", str(self.cache_version), "--species", self.species, "--assembly", self.assembly,
               "--symbol", "--canonical", "--biotype", "--numbers", "--hgvs", "--protein", "--no_stats", "--force_overwrite", "--fork", str(self.fork)]
        if self.fasta:
            cmd += ["--fasta", self.fasta]
        return cmd + list(self.extra_args)

    def describe(self) -> dict[str, Any]:
        return {"tool": self.name, "tool_version": self.version, "cache_version": self.cache_version, "assembly": self.assembly, "cache_dir_name": Path(self.cache_dir).name}

    def annotate_variants(self, variants: list[dict[str, Any]], workdir: str | Path) -> dict[str, list[dict[str, Any]]]:
        exe = shutil.which(self.cmd)
        if not exe:
            raise AnnotatorUnavailable("Ensembl VEP executable not found; install a pinned VEP or use the offline gene-model annotator")
        wd = Path(workdir)
        wd.mkdir(parents=True, exist_ok=True)
        src, dst = wd / "vep_input.vcf", wd / "vep_output.vcf"
        with open(src, "w", encoding="utf-8") as fh:
            fh.write("##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n")
            for v in variants:
                fh.write(f"{v['chrom']}\t{v['pos']}\t{v['key']}\t{v['ref']}\t{v['alt']}\t.\t.\t.\n")
        proc = subprocess.run(self.build_command(str(src), str(dst), exe), capture_output=True, text=True, timeout=self.timeout)
        if proc.returncode != 0:
            raise PipelineError("VEP failed", code="VEP_FAILED", details={"stderr_tail": proc.stderr[-500:]})
        meta, ann = parse_vep_vcf(dst)
        self.version = meta.get("version", self.version)
        return ann


def parse_vep_vcf(path: str | Path) -> tuple[dict[str, Any], dict[str, list[dict[str, Any]]]]:
    """Parse `vep --vcf` output. The CSQ field order is read from the header (never assumed)."""
    meta: dict[str, Any] = {}
    fields: list[str] = []
    out: dict[str, list[dict[str, Any]]] = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("##VEP="):
                kv = dict(re.findall(r'([\w\-]+)=("[^"]*"|\S+)', line[6:]))
                kv = {k: v.strip('"') for k, v in kv.items()}
                meta = {"version": line[6:].split()[0].strip('"'), "cache": kv.get("cache"), "ensembl": kv.get("ensembl"), "assembly": kv.get("assembly"), "raw": line.strip()[:500]}
            elif line.startswith("##INFO=<ID=CSQ"):
                d = parse_structured(line.rstrip("\n")[len("##INFO=<"):-1])
                m = re.search(r"Format:\s*(\S+)", d.get("Description", ""))
                if m:
                    fields = m.group(1).split("|")
            elif line.startswith("#"):
                continue
            else:
                if not fields:
                    raise PipelineError("VEP output lacks a CSQ Format header", code="VEP_BAD_OUTPUT")
                c = line.rstrip("\n").split("\t")
                key = c[2]
                info = dict(i.split("=", 1) for i in c[7].split(";") if "=" in i)
                anns = []
                for entry in info.get("CSQ", "").split(","):
                    if not entry:
                        continue
                    row = dict(zip(fields, [unquote(x) for x in entry.split("|")], strict=False))
                    cons = [x for x in row.get("Consequence", "").split("&") if x] or ["intergenic_variant"]
                    cons = sorted(cons, key=lambda x: SEV_RANK.get(x, 99))
                    hc, hp = row.get("HGVSc", ""), row.get("HGVSp", "")
                    anns.append({
                        "gene_symbol": row.get("SYMBOL") or None, "gene_id": row.get("Gene") or None, "transcript_id": row.get("Feature") or None,
                        "biotype": row.get("BIOTYPE") or None, "canonical": row.get("CANONICAL") == "YES", "mane_select": bool(row.get("MANE_SELECT")),
                        "strand": {"1": "+", "-1": "-"}.get(row.get("STRAND", ""), None), "consequence": "&".join(cons), "consequences": cons,
                        "most_severe": cons[0], "impact": row.get("IMPACT") or impact_of(cons[0]),
                        "hgvs_c": ("c." + hc.split(":c.", 1)[1]) if ":c." in hc else None, "hgvs_p": ("p." + hp.split(":p.", 1)[1]) if ":p." in hp else None,
                        "protein_position": int(re.split(r"[-/]", row["Protein_position"])[0]) if re.match(r"^\d+", row.get("Protein_position", "")) else None,
                        "amino_acids": row.get("Amino_acids") or None, "codons": row.get("Codons") or None, "exon": row.get("EXON") or None, "intron": row.get("INTRON") or None,
                        "annotation_source": "ensembl-vep", "annotation_version": meta.get("version", "unknown"), "notes": [],
                    })
                anns.sort(key=lambda x: (not x["canonical"], SEV_RANK.get(x["most_severe"], 99), x["transcript_id"] or ""))
                out[key] = anns
    return meta, out
