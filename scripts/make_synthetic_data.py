#!/usr/bin/env python3
"""Deterministic generator for the SYNTHETIC OncoInterpret demo/test dataset (stdlib only).

Everything here is fictional: gene symbols (SYNG1-3), assembly (SYNTHETIC-MINI-1), evidence records, therapies and cohort.
Expected annotation truths are derived from the DESIGN (codon-level reasoning), independently of the pipeline.
Usage: python scripts/make_synthetic_data.py [--out datasets/synthetic]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path

SEED = 20260101
ASSEMBLY = "SYNTHETIC-MINI-1"
RELEASE = "SYNTHETIC-FIXTURE-1"
RETRIEVED = "2026-01-01T00:00:00+00:00"
CONTIGS = {"chrS1": 9000, "chrS2": 12000}
CODE = {}
_B = "TCAG"
_A = "FFLLSSSSYY**CC*WLLLLPPPPHHQQRRRRIIIMTTTTNNKKSSRRVVVVAAAADDEEGGGG"
for _i, (x, y, z) in enumerate((x, y, z) for x in _B for y in _B for z in _B):
    CODE[x + y + z] = _A[_i]
SENSE = [c for c, a in CODE.items() if a != "*"]
COMP = str.maketrans("ACGT", "TGCA")
rc = lambda s: s.translate(COMP)[::-1]  # noqa: E731

# gene designs: exons asc genomic, cds segments asc genomic, strand, codon overrides {codon_index(1-based): codon}
GENES = {
    "SYNG1": dict(contig="chrS1", strand="+", exons=[(1001, 1200), (1500, 1649), (2000, 2149), (2600, 2799)], cds=[(1051, 1200), (1500, 1649), (2000, 2149), (2600, 2719)],
                  over={1: "ATG", 20: "CTG", 40: "CGG", 60: "TGG", 80: "GGC", 90: "GAC", 109: "AAT", 110: "GAG", 111: "CCA", 130: "GCA", 140: "GTC"}),
    "SYNG2": dict(contig="chrS1", strand="-", exons=[(5000, 5099), (5400, 5549), (5900, 6099)], cds=[(5040, 5099), (5400, 5549), (5900, 6049)],
                  over={1: "ATG", 25: "GAA", 60: "GAA", 61: "AAG"}),
    "SYNG3": dict(contig="chrS2", strand="+", exons=[(800, 999), (1400, 1599)], cds=[(850, 999), (1400, 1489)],
                  over={1: "ATG", 20: "TCG", 30: "GCC", 31: "CCA", 45: "GAT", 70: "CCG"}),
}


class Gene:
    def __init__(self, sym: str, d: dict, rng: random.Random):
        self.sym, self.d = sym, d
        self.strand, self.contig = d["strand"], d["contig"]
        n = sum(e - s + 1 for s, e in d["cds"]) // 3
        cod = [rng.choice(SENSE) for _ in range(n)]
        for i, c in d["over"].items():
            cod[i - 1] = c
        cod[-1] = "TGA"
        # avoid accidental homopolymer runs >=4 around designed indel codons by construction elsewhere is not needed
        self.codons = cod
        self.cds = "".join(cod)
        self.tx_segs = d["cds"] if self.strand == "+" else d["cds"][::-1]

    def cds_to_genomic(self, k: int) -> int:
        """1-based CDS coordinate -> genomic coordinate (independent of the pipeline implementation)."""
        left = k
        for s, e in self.tx_segs:
            ln = e - s + 1
            if left <= ln:
                return s + left - 1 if self.strand == "+" else e - left + 1
            left -= ln
        raise ValueError(k)

    def plus_base(self, k: int) -> str:
        b = self.cds[k - 1]
        return b if self.strand == "+" else b.translate(COMP)


def build(rng: random.Random):
    genes = {s: Gene(s, d, rng) for s, d in GENES.items()}
    seqs = {c: [rng.choice("ACGT") for _ in range(n)] for c, n in CONTIGS.items()}
    for g in genes.values():
        s = seqs[g.contig]
        asc = g.d["cds"]
        plus = g.cds if g.strand == "+" else rc(g.cds)
        off = 0
        for a, b in asc:
            ln = b - a + 1
            s[a - 1:b] = list(plus[off:off + ln])
            off += ln
        ex = g.d["exons"]
        for (a1, b1), (a2, b2) in zip(ex, ex[1:]):  # introns: GT..AG in transcript orientation
            lo, hi = b1 + 1, a2 - 1
            if g.strand == "+":
                s[lo - 1:lo + 1] = list("GT")
                s[hi - 2:hi] = list("AG")
            else:
                s[lo - 1:lo + 1] = list("CT")  # revcomp(AG) at genomic low end (acceptor)
                s[hi - 2:hi] = list("AC")      # revcomp(GT) at genomic high end (donor)
    return genes, {c: "".join(v) for c, v in seqs.items()}


def alt_of(base: str) -> str:
    return {"A": "G", "C": "T", "G": "A", "T": "C"}[base]


def translate(c: str) -> str:
    out = ""
    for i in range(0, len(c) - len(c) % 3, 3):
        out += CODE[c[i:i + 3]]
        if out[-1] == "*":
            break
    return out


A3 = {"A": "Ala", "R": "Arg", "N": "Asn", "D": "Asp", "C": "Cys", "Q": "Gln", "E": "Glu", "G": "Gly", "H": "His", "I": "Ile", "L": "Leu", "K": "Lys",
      "M": "Met", "F": "Phe", "P": "Pro", "S": "Ser", "T": "Thr", "W": "Trp", "Y": "Tyr", "V": "Val", "*": "Ter"}


def design(genes, seqs):
    """Return designed variants: dict(name -> info). Coordinates are plus-strand, VCF style (possibly NOT normalized)."""
    D = {}

    def at(contig, pos):
        return seqs[contig][pos - 1]

    def snv_cds(name, gene, k, alt_tx, cons, hgvs_p, note=""):
        g = genes[gene]
        gp = g.cds_to_genomic(k)
        ref = at(g.contig, gp)
        assert ref == g.plus_base(k)
        alt = alt_tx if g.strand == "+" else alt_tx.translate(COMP)
        D[name] = dict(gene=gene, contig=g.contig, pos=gp, ref=ref, alt=alt, key_pos=gp, key_ref=ref, key_alt=alt, consequence=cons,
                       hgvs_c=f"c.{k}{g.cds[k - 1]}>{alt_tx}", hgvs_p=hgvs_p, note=note)

    g1, g2, g3 = genes["SYNG1"], genes["SYNG2"], genes["SYNG3"]
    snv_cds("g1_missense", "SYNG1", 119, "A", "missense_variant", "p.Arg40Gln", "analogue of a recurrent hotspot-style missense (fictional)")
    snv_cds("g1_stop", "SYNG1", 180, "A", "stop_gained", "p.Trp60Ter")
    snv_cds("g1_syn", "SYNG1", 240, "A", "synonymous_variant", "p.Gly80=")
    snv_cds("g1_common_syn", "SYNG1", 60, "A", "synonymous_variant", "p.Leu20=")
    snv_cds("g1_lowqual", "SYNG1", 418, "A", "missense_variant", "p.Val140Ile")
    snv_cds("g1_germline_rare", "SYNG1", 389, "T", "missense_variant", "p.Ala130Val")
    snv_cds("g2_missense", "SYNG2", 73, "A", "missense_variant", "p.Glu25Lys", "minus-strand gene: genomic alleles are complemented")
    snv_cds("g3_missense", "SYNG3", 209, "T", "missense_variant", "p.Pro70Leu")
    snv_cds("g3_lowdepth", "SYNG3", 59, "T", "missense_variant", "p.Ser20Leu")
    snv_cds("g3_common_germline", "SYNG3", 133, "A", "missense_variant", "p.Asp45Asn")
    # multiallelic site: codon 90 GAC, position 2 (A) -> G (Gly) and T (Val)
    gp = g1.cds_to_genomic(269)
    assert at("chrS1", gp) == "A"
    D["g1_multi_G"] = dict(gene="SYNG1", contig="chrS1", pos=gp, ref="A", alt="G", key_pos=gp, key_ref="A", key_alt="G", consequence="missense_variant", hgvs_c="c.269A>G", hgvs_p="p.Asp90Gly")
    D["g1_multi_T"] = dict(gene="SYNG1", contig="chrS1", pos=gp, ref="A", alt="T", key_pos=gp, key_ref="A", key_alt="T", consequence="missense_variant", hgvs_c="c.269A>T", hgvs_p="p.Asp90Val")
    # in-frame deletion of codon 110 (GAG) c.328_330del ; anchor = CDS 327
    a, b = g1.cds_to_genomic(327), g1.cds_to_genomic(330)
    D["g1_inframe_del"] = dict(gene="SYNG1", contig="chrS1", pos=a, ref=seqs["chrS1"][a - 1:b], alt=seqs["chrS1"][a - 1], key_pos=a, key_ref=seqs["chrS1"][a - 1:b], key_alt=seqs["chrS1"][a - 1],
                               consequence="inframe_deletion", hgvs_c="c.328_330del", hgvs_p="p.Glu110del")
    # SYNG2 (minus) frameshift: delete one A of CDS run 179-182 (plus strand: T-run). Written RIGHT-aligned in VCF; normalized is leftmost genomic.
    lo = g2.cds_to_genomic(182)  # genomic lowest of the run (tx 3'-most)
    hi = g2.cds_to_genomic(179)
    assert seqs["chrS1"][lo - 1:hi] == "TTTT"
    anchor_left = lo - 1
    D["g2_frameshift_del"] = dict(gene="SYNG2", contig="chrS1", pos=hi - 0, ref="TT", alt="T", key_pos=anchor_left, key_ref=seqs["chrS1"][anchor_left - 1] + "T", key_alt=seqs["chrS1"][anchor_left - 1],
                                  consequence="frameshift_variant", hgvs_c="c.182del", hgvs_p=None, note="VCF record is right-aligned on purpose (normalization test)")
    D["g2_frameshift_del"]["pos"] = hi - 1  # anchor = second-highest T, REF=TT spans hi-1..hi
    D["g2_frameshift_del"]["key_pos"] = lo - 1
    D["g2_frameshift_del"]["key_ref"] = seqs["chrS1"][lo - 2] + "T"
    D["g2_frameshift_del"]["key_alt"] = seqs["chrS1"][lo - 2]
    # SYNG3 frameshift insertion: insert C after CDS 92 (C-run 89-92); VCF right-aligned (anchor C at 92), normalized anchor = G at CDS 88
    p92, p88 = g3.cds_to_genomic(92), g3.cds_to_genomic(88)
    D["g3_frameshift_ins"] = dict(gene="SYNG3", contig="chrS2", pos=p92, ref="C", alt="CC", key_pos=p88, key_ref="G", key_alt="GC", consequence="frameshift_variant", hgvs_c="c.92dup", hgvs_p=None,
                                  note="VCF record is right-aligned on purpose (normalization test)")
    # splice / UTR / intronic (SYNG1, + strand)
    for name, p, cons, hc in [("g1_splice_donor", 1202, "splice_donor_variant&intron_variant", "c.150+2{r}>{a}"), ("g1_splice_region", 1206, "splice_region_variant&intron_variant", "c.150+6{r}>{a}"),
                              ("g1_deep_intron", 1400, "intron_variant", "c.151-100{r}>{a}"), ("g1_utr5", 1020, "5_prime_UTR_variant", "c.-31{r}>{a}")]:
        r = at("chrS1", p)
        a_ = alt_of(r)
        D[name] = dict(gene="SYNG1", contig="chrS1", pos=p, ref=r, alt=a_, key_pos=p, key_ref=r, key_alt=a_, consequence=cons, hgvs_c=hc.format(r=r, a=a_), hgvs_p=None)
    r = at("chrS2", 1100)
    D["g3_nocall_intron"] = dict(gene="SYNG3", contig="chrS2", pos=1100, ref=r, alt=alt_of(r), key_pos=1100, key_ref=r, key_alt=alt_of(r), consequence="intron_variant", hgvs_c=f"c.150+101{r}>{alt_of(r)}", hgvs_p=None)
    r = at("chrS2", 11000)
    D["intergenic"] = dict(gene=None, contig="chrS2", pos=11000, ref=r, alt=alt_of(r), key_pos=11000, key_ref=r, key_alt=alt_of(r), consequence="intergenic_variant", hgvs_c=None, hgvs_p=None)
    r = at("chrS2", 3000)
    D["g3_downstream"] = dict(gene="SYNG3", contig="chrS2", pos=3000, ref=r, alt=alt_of(r), key_pos=3000, key_ref=r, key_alt=alt_of(r), consequence="downstream_gene_variant", hgvs_c=None, hgvs_p=None, design_only=True)
    # independent frameshift protein truth
    for nm, g, k_del in [("g2_frameshift_del", g2, 182)]:
        cds = g.cds
        new = cds[:k_del - 1] + cds[k_del:]
        D[nm]["hgvs_p_prefix"] = _fs_prefix(cds, new)
    cds3 = g3.cds
    D["g3_frameshift_ins"]["hgvs_p_prefix"] = _fs_prefix(cds3, cds3[:92] + "C" + cds3[92:])
    return D


def _fs_prefix(cds: str, new: str) -> str:
    rp, ap = translate(cds), translate(new)
    i = next(i for i in range(min(len(rp), len(ap))) if rp[i] != ap[i])
    return f"p.{A3[rp[i]]}{i + 1}"


def vcf_header(samples, caller="synthetic-generator"):
    h = ["##fileformat=VCFv4.2", f"##source={caller} (SYNTHETIC DATA - fictional)", f"##reference={ASSEMBLY}"]
    h += [f"##contig=<ID={c},length={n},assembly={ASSEMBLY}>" for c, n in CONTIGS.items()]
    h += ['##FILTER=<ID=PASS,Description="All filters passed">', '##FILTER=<ID=LowQual,Description="Low quality (synthetic)">',
          '##INFO=<ID=DP,Number=1,Type=Integer,Description="Total depth">',
          '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">', '##FORMAT=<ID=AD,Number=R,Type=Integer,Description="Allelic depths">',
          '##FORMAT=<ID=DP,Number=1,Type=Integer,Description="Read depth">']
    h.append("#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\t" + "\t".join(samples))
    return h


def row(v, alts=None, filt="PASS", qual=100, cols=()):
    return "\t".join(map(str, [v["contig"], v["pos"], ".", v["ref"], alts or v["alt"], qual, filt, ".", "GT:AD:DP", *cols]))


def sc(ref_d, alt_d, gt="0/1"):
    return f"{gt}:{ref_d},{alt_d}:{ref_d + alt_d}"


def stored_gzip(data: bytes) -> bytes:
    """gzip container with UNCOMPRESSED (stored) deflate blocks: byte-identical on every platform/zlib build (compressed output is not)."""
    import struct
    import zlib
    chunks = [data[i:i + 65535] for i in range(0, len(data), 65535)] or [b""]
    body = b"".join(struct.pack("<BHH", int(i == len(chunks) - 1), len(c), len(c) ^ 0xFFFF) + c for i, c in enumerate(chunks))
    return b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\xff" + body + struct.pack("<II", zlib.crc32(data) & 0xFFFFFFFF, len(data) & 0xFFFFFFFF)


def write_vcfs(out: Path, D: dict, seqs):
    v = out / "vcf"
    (v / "invalid").mkdir(parents=True, exist_ok=True)
    # tumor-only SAMPLE-TUMOR-001 (documented in expected.json)
    rows = []
    spec = [("g1_missense", sc(60, 40), "PASS"), ("g1_stop", sc(55, 25), "PASS"), ("g1_syn", sc(70, 30), "PASS"), ("g1_common_syn", sc(50, 50), "PASS"),
            ("g1_inframe_del", sc(45, 22), "PASS"), ("g1_splice_donor", sc(40, 18), "PASS"), ("g1_splice_region", sc(38, 14), "PASS"), ("g1_deep_intron", sc(35, 12), "PASS"),
            ("g1_utr5", sc(33, 11), "PASS"), ("g1_lowqual", sc(30, 9), "LowQual"), ("g2_missense", sc(52, 28), "PASS"), ("g2_frameshift_del", sc(48, 20), "PASS"),
            ("g3_missense", sc(44, 21), "PASS"), ("g3_lowdepth", sc(4, 2), "PASS"), ("g3_common_germline", sc(41, 39), "PASS"), ("g3_frameshift_ins", sc(46, 19), "PASS"),
            ("g3_nocall_intron", "./.:.:.", "PASS"), ("intergenic", sc(37, 13), "PASS")]
    for name, cols, filt in spec:
        rows.append((D[name]["contig"], D[name]["pos"], row(D[name], filt=filt, cols=[cols])))
    m = D["g1_multi_G"]
    rows.append((m["contig"], m["pos"], row(m, alts="G,T", cols=["0/1/2:50,20,12:82"])))
    rows.sort(key=lambda t: (t[0], t[1]))
    (v / "tumor_only_001.vcf").write_text("\n".join(vcf_header(["SAMPLE-TUMOR-001"]) + [r[2] for r in rows]) + "\n")
    # tumor-normal SAMPLE-TUMOR-002 / SAMPLE-NORMAL-002
    rows = []
    spec2 = [("g1_missense", sc(60, 40), sc(60, 0, "0/0")), ("g1_stop", sc(55, 25), sc(50, 0, "0/0")), ("g2_missense", sc(52, 28), sc(48, 0, "0/0")),
             ("g3_missense", sc(44, 21), sc(40, 0, "0/0")), ("g3_common_germline", sc(41, 39), sc(45, 44)), ("g1_germline_rare", sc(30, 27), sc(36, 33)), ("g1_syn", sc(70, 30), sc(65, 0, "0/0"))]
    for name, t, n in spec2:
        rows.append((D[name]["contig"], D[name]["pos"], row(D[name], cols=[t, n])))
    rows.sort(key=lambda t: (t[0], t[1]))
    (v / "tumor_normal_002.vcf").write_text("\n".join(vcf_header(["SAMPLE-TUMOR-002", "SAMPLE-NORMAL-002"]) + [r[2] for r in rows]) + "\n")
    # ---- invalid files
    good = (v / "tumor_only_001.vcf").read_text().splitlines()
    body = [l for l in good if not l.startswith("#")]
    (v / "invalid" / "missing_header.vcf").write_text("\n".join(body) + "\n")
    hdr_b37 = [l.replace("length=9000", "length=9001") if l.startswith("##contig=<ID=chrS1") else l for l in good if l.startswith("#")]
    (v / "invalid" / "contig_length_mismatch.vcf").write_text("\n".join(hdr_b37 + body) + "\n")
    hdr = [l for l in good if l.startswith("#")]
    bad_ref = body[0].split("\t")
    bad_ref[3] = next(b for b in "ACGT" if b not in (bad_ref[3], bad_ref[4]))  # differs from both REF and ALT
    (v / "invalid" / "ref_mismatch.vcf").write_text("\n".join(hdr + ["\t".join(bad_ref)] + body[1:]) + "\n")
    (v / "invalid" / "malformed_line.vcf").write_text("\n".join(hdr + ["chrS1\tnotanumber\t.\tA\tG\t50\tPASS\t.\tGT:AD:DP\t0/1:5,5:10"] + body[:2]) + "\n")
    unk = body[0].split("\t")
    unk[0] = "chrUnknown"
    (v / "invalid" / "unknown_contig.vcf").write_text("\n".join(hdr + ["\t".join(unk)]) + "\n")
    # GRCh37-style header against the synthetic reference declared as GRCh38-like detection is covered in unit tests (header-only)
    import gzip
    raw = ("\n".join(good) + "\n").encode()
    p = v / "invalid" / "truncated.vcf.gz"
    p.write_bytes(stored_gzip(raw)[:-30])  # truncated on purpose


def write_reference(out: Path, genes, seqs):
    r = out / "reference"
    r.mkdir(parents=True, exist_ok=True)
    (r / "synthetic_mini.fa.fai").unlink(missing_ok=True)  # never leave a stale index
    with open(r / "synthetic_mini.fa", "w") as fh:
        for c, s in seqs.items():
            fh.write(f">{c} {ASSEMBLY} synthetic\n")
            for i in range(0, len(s), 60):
                fh.write(s[i:i + 60] + "\n")
    a = out / "annotation"
    a.mkdir(exist_ok=True)
    lines = ["##gff-version 3", f"# SYNTHETIC gene model for {ASSEMBLY}: fictional genes"]
    for i, (sym, g) in enumerate(genes.items(), 1):
        ex = g.d["exons"]
        gs, ge = ex[0][0], ex[-1][1]
        gid, tid = f"SYNG{i:04d}", f"SYNT{i:04d}.1"
        lines.append(f"{g.contig}\tsynthetic\tgene\t{gs}\t{ge}\t.\t{g.strand}\t.\tID=gene:{gid};Name={sym};biotype=protein_coding")
        lines.append(f"{g.contig}\tsynthetic\tmRNA\t{gs}\t{ge}\t.\t{g.strand}\t.\tID=transcript:{tid};Parent=gene:{gid};Name={sym}-201;biotype=protein_coding;tag=Ensembl_canonical")
        for s, e in ex:
            lines.append(f"{g.contig}\tsynthetic\texon\t{s}\t{e}\t.\t{g.strand}\t.\tParent=transcript:{tid}")
        for s, e in g.d["cds"]:
            lines.append(f"{g.contig}\tsynthetic\tCDS\t{s}\t{e}\t.\t{g.strand}\t0\tParent=transcript:{tid}")
    (a / "synthetic_genes.gff3").write_text("\n".join(lines) + "\n")


def write_evidence(out: Path, D: dict):
    e = out / "evidence"
    e.mkdir(exist_ok=True)

    def vrow(n, vid, extra):
        d = D[n]
        return f"{d['contig']}\t{d['key_pos']}\t{vid}\t{d['key_ref']}\t{d['key_alt']}\t.\t.\t{extra}"

    hdr = lambda src, extra: ["##fileformat=VCFv4.2", f"##source={src}", f"##fileDate=2026-01-01", f"##reference={ASSEMBLY}", *extra] + [f"##contig=<ID={c},length={n}>" for c, n in CONTIGS.items()]  # noqa: E731
    cv = hdr("ClinVar-format SYNTHETIC FIXTURE (fictional records)", [
        '##INFO=<ID=CLNSIG,Number=.,Type=String,Description="Clinical significance">', '##INFO=<ID=CLNREVSTAT,Number=.,Type=String,Description="Review status">',
        '##INFO=<ID=CLNDN,Number=.,Type=String,Description="Condition names">', '##INFO=<ID=ALLELEID,Number=1,Type=Integer,Description="Allele ID">',
        '##INFO=<ID=GENEINFO,Number=1,Type=String,Description="Gene">']) + ["#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO"]
    cvrows = [("g1_missense", "SYN0001", "Pathogenic", "criteria_provided,_multiple_submitters,_no_conflicts", "Synthetic_disorder_A", "SYNG1:1"),
              ("g1_stop", "SYN0002", "Pathogenic", "reviewed_by_expert_panel", "Synthetic_disorder_A", "SYNG1:1"),
              ("g2_missense", "SYN0003", "Uncertain_significance", "criteria_provided,_single_submitter", "not_provided", "SYNG2:2"),
              ("g3_common_germline", "SYN0004", "Benign", "criteria_provided,_single_submitter", "not_specified", "SYNG3:3"),
              ("g3_missense", "SYN0005", "Conflicting_classifications_of_pathogenicity", "criteria_provided,_conflicting_classifications", "Synthetic_disorder_B", "SYNG3:3")]
    rows = sorted([(D[n]["contig"], D[n]["key_pos"], vrow(n, vid, f"ALLELEID={i + 9000001};CLNSIG={s};CLNREVSTAT={r};CLNDN={dn};GENEINFO={gi}")) for i, (n, vid, s, r, dn, gi) in enumerate(cvrows)])
    (e / "clinvar_synthetic.vcf").write_text("\n".join(cv + [r[2] for r in rows]) + "\n")
    gn = hdr("gnomAD-format SYNTHETIC FIXTURE (fictional frequencies)", [
        '##INFO=<ID=AF,Number=A,Type=Float,Description="Alt allele frequency">', '##INFO=<ID=AC,Number=A,Type=Integer,Description="Alt allele count">',
        '##INFO=<ID=AN,Number=1,Type=Integer,Description="Total alleles">', '##INFO=<ID=nhomalt,Number=A,Type=Integer,Description="Homozygotes">',
        '##INFO=<ID=AF_grpmax,Number=A,Type=Float,Description="Max group AF">']) + ["#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO"]
    gnrows = [("g3_common_germline", 0.21, 31500, 150000, 3000, 0.25), ("g1_missense", 0.00002, 3, 150000, 0, 0.00004), ("g1_common_syn", 0.12, 18000, 150000, 1200, 0.15)]
    rows = sorted([(D[n]["contig"], D[n]["key_pos"], vrow(n, ".", f"AF={af};AC={ac};AN={an};nhomalt={nh};AF_grpmax={gm}")) for n, af, ac, an, nh, gm in gnrows])
    (e / "gnomad_synthetic.vcf").write_text("\n".join(gn + [r[2] for r in rows]) + "\n")
    vh = "variant_id\tgene\tvariant_name\tchromosome\tstart\tstop\treference_bases\tvariant_bases\treference_build\tvariant_civic_url"
    cvars = [(1, "g1_missense", "R40Q"), (2, "g2_missense", "E25K"), (3, "g3_frameshift_ins", "P31fs"), (4, "g1_stop", "W60*")]
    vl = [vh]
    for vid, n, nm in cvars:
        d = D[n]
        vl.append(f"{vid}\t{d['gene']}\t{nm}\t{d['contig']}\t{d['key_pos']}\t{d['key_pos'] + len(d['key_ref']) - 1}\t{d['key_ref']}\t{d['key_alt']}\t{ASSEMBLY}\tsynthetic://civic-fixture/variants/{vid}")
    (e / "civic_variants.tsv").write_text("\n".join(vl) + "\n")
    eh = "evidence_id\tvariant_id\tdisease\tdoid\ttherapies\ttherapy_interaction_type\tevidence_type\tevidence_direction\tevidence_level\tsignificance\tevidence_statement\tcitation\tevidence_status\tvariant_origin\tlast_review_date\tevidence_civic_url"
    stmt = "SYNTHETIC FIXTURE - fictitious record for software testing only; not real evidence."
    ev = [eh,
          f"9001\t1\tSynthetic carcinoma (demo)\tSYNTHETIC:0001\tDEMO-THERAPY-A\t\tPREDICTIVE\tSUPPORTS\tB\tSENSITIVITYRESPONSE\t{stmt}\tSYNTHETIC-CITATION-1\taccepted\tSOMATIC\t2026-01-01\tsynthetic://civic-fixture/evidence/9001",
          f"9002\t1\tSynthetic carcinoma (demo)\tSYNTHETIC:0001\t\t\tPROGNOSTIC\tSUPPORTS\tC\tPOOR_OUTCOME\t{stmt}\tSYNTHETIC-CITATION-2\taccepted\tSOMATIC\t2026-01-01\tsynthetic://civic-fixture/evidence/9002",
          f"9003\t2\tSynthetic sarcoma (demo)\tSYNTHETIC:0002\tDEMO-THERAPY-B\t\tPREDICTIVE\tSUPPORTS\tC\tSENSITIVITYRESPONSE\t{stmt}\tSYNTHETIC-CITATION-3\taccepted\tSOMATIC\t2026-01-01\tsynthetic://civic-fixture/evidence/9003",
          f"9004\t3\tSynthetic carcinoma (demo)\tSYNTHETIC:0001\t\t\tPROGNOSTIC\tSUPPORTS\tD\tBETTER_OUTCOME\t{stmt}\tSYNTHETIC-CITATION-4\taccepted\tSOMATIC\t2026-01-01\tsynthetic://civic-fixture/evidence/9004",
          f"9005\t4\tSynthetic carcinoma (demo)\tSYNTHETIC:0001\tDEMO-THERAPY-A\t\tPREDICTIVE\tSUPPORTS\tD\tSENSITIVITYRESPONSE\t{stmt}\tSYNTHETIC-CITATION-5\taccepted\tSOMATIC\t2026-01-01\tsynthetic://civic-fixture/evidence/9005",
          f"9006\t2\tSynthetic carcinoma (demo)\tSYNTHETIC:0001\tDEMO-THERAPY-B\t\tPREDICTIVE\tSUPPORTS\tE\tSENSITIVITYRESPONSE\t{stmt}\tSYNTHETIC-CITATION-6\tsubmitted\tSOMATIC\t2026-01-01\tsynthetic://civic-fixture/evidence/9006"]
    (e / "civic_evidence.tsv").write_text("\n".join(ev) + "\n")


def write_cohort(out: Path):
    c = out / "cohort" / "synthetic_demo_study"
    c.mkdir(parents=True, exist_ok=True)
    n = 50
    samples = [f"SYN-S{i:03d}" for i in range(1, n + 1)]
    (c / "meta_study.txt").write_text("type_of_cancer: synthetic\ncancer_study_identifier: synthetic_demo_study\nname: Synthetic demo cohort (fictional)\n"
                                      f"description: SYNTHETIC fixture cohort of {n} fictional samples\nreference_genome: {ASSEMBLY}\n")
    (c / "data_clinical_sample.txt").write_text("#Patient Identifier\tSample Identifier\tCancer Type\n#Patient\tSample\tSample\n#STRING\tSTRING\tSTRING\n#1\t1\t1\nPATIENT_ID\tSAMPLE_ID\tCANCER_TYPE\n"
                                                + "".join(f"P{i:03d}\t{s}\tSynthetic carcinoma (demo)\n" for i, s in enumerate(samples, 1)))
    muts = ["Hugo_Symbol\tTumor_Sample_Barcode\tHGVSp_Short\tVariant_Classification\tNCBI_Build"]
    for i in range(14):
        muts.append(f"SYNG1\t{samples[i]}\t{'p.R40Q' if i < 6 else 'p.W60*' if i < 9 else 'p.D90G'}\t{'Missense_Mutation' if i < 6 or i >= 9 else 'Nonsense_Mutation'}\t{ASSEMBLY}")
    for i in range(20, 29):
        muts.append(f"SYNG2\t{samples[i]}\tp.E25K\tMissense_Mutation\t{ASSEMBLY}")
    for i in range(40, 45):
        muts.append(f"SYNG3\t{samples[i]}\tp.P70L\tMissense_Mutation\t{ASSEMBLY}")
    (c / "data_mutations.txt").write_text("\n".join(muts) + "\n")
    (c / "cases_sequenced.txt").write_text("cancer_study_identifier: synthetic_demo_study\nstable_id: synthetic_demo_study_sequenced\ncase_list_ids: " + "\t".join(samples) + "\n")


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write_manifest_and_expected(out: Path, D: dict, genes):
    files = sorted(p for p in out.rglob("*") if p.is_file() and p.name not in {"manifest.yaml", "expected.json"} and not p.name.endswith(".fai"))
    lines = ["# SYNTHETIC dataset manifest (generated by scripts/make_synthetic_data.py; do not edit by hand)", "dataset: oncointerpret-synthetic", "provider: OncoInterpret project (generated)",
             f"version: {RELEASE}", f"assembly: {ASSEMBLY}", f"download_date: '{RETRIEVED}'  # generation timestamp (fixed for reproducibility)", "license: CC0-1.0 (fictional data, no third-party content)",
             "intended_use: software tests and demo only; contains NO real genomic, clinical, or database records", "known_limitations: fictional genes/evidence; tiny genome; not representative of real data", f"seed: {SEED}", "files:"]
    for p in files:
        lines.append(f"  - path: {p.relative_to(out).as_posix()}\n    sha256: {sha(p)}\n    bytes: {p.stat().st_size}")
    (out / "manifest.yaml").write_text("\n".join(lines) + "\n")
    exp = {"assembly": ASSEMBLY, "design_note": "Truths derived from codon-level design in make_synthetic_data.py, independent of pipeline output.",
           "variants": {k: {kk: vv for kk, vv in v.items() if kk != "note"} for k, v in D.items()}, "cds": {s: g.cds for s, g in genes.items()}}
    (out / "expected.json").write_text(json.dumps(exp, indent=1, sort_keys=True) + "\n")


def main(out: Path) -> None:
    rng = random.Random(SEED)
    genes, seqs = build(rng)
    D = design(genes, seqs)
    out.mkdir(parents=True, exist_ok=True)
    write_reference(out, genes, seqs)
    write_vcfs(out, D, seqs)
    write_evidence(out, D)
    write_cohort(out)
    write_manifest_and_expected(out, D, genes)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "datasets" / "synthetic"))
    main(Path(ap.parse_args().out))
    print("synthetic dataset written")
