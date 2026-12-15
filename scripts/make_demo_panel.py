#!/usr/bin/env python3
"""Deterministic generator for the OncoInterpret DEMO PANEL dataset (stdlib only).

A compact, *generated* genome ("ONCO-DEMO-PANEL-1") carrying eight real cancer-gene symbols with their real strands, real protein lengths and the real
hotspot codons (TP53 R175H, KRAS G12C, BRAF V600E, EGFR L858R, ...). Sequences, coordinates, exon layouts, evidence records and cohort are GENERATED:
this is NOT GRCh38, contains NO real patient data and the evidence/ClinVar/gnomAD/CIViC-style records are illustrative (written from widely known public
knowledge for software demonstration), not official database releases. Verify against the live sources before any real use.
Truths in expected.json are derived from the codon-level design, independently of the pipeline.
Usage: python scripts/make_demo_panel.py [--out datasets/demo_panel]
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_synthetic_data as S  # noqa: E402  (reuses Gene, codon table, VCF row helpers)

SEED = 20261201
ASSEMBLY = "ONCO-DEMO-PANEL-1"
RELEASE = "DEMO-PANEL-1.0"
RETRIEVED = "2026-12-01T00:00:00+00:00"
NOTE = "ILLUSTRATIVE RECORD written for software demonstration from widely known public knowledge; not an official database release; verify before any real use."

# symbol -> (contig, strand, protein length in aa, codon overrides {codon: triplet}); order = layout order on the contig
PANEL = {
    "NRAS": ("chr1", "-", 189, {1: "ATG", 61: "CAA"}),
    "IDH1": ("chr2", "-", 414, {1: "ATG", 132: "CGT"}),
    "PIK3CA": ("chr3", "+", 1068, {1: "ATG", 545: "GAG", 1047: "CAT"}),
    "BRAF": ("chr7", "-", 766, {1: "ATG", 600: "GTG"}),
    "EGFR": ("chr7", "+", 1210, {1: "ATG", 521: "AGG", 745: "AAG", 746: "GAA", 747: "TTA", 748: "AGA", 749: "GAA", 750: "GCA", 751: "ACA", 752: "TCT", 790: "ACG", 858: "CTG"}),
    "PTEN": ("chr10", "+", 403, {1: "ATG", 130: "CGA", 266: "GAT", 267: "GCA", 268: "GGC"}),
    "KRAS": ("chr12", "-", 189, {1: "ATG", 12: "GGT", 13: "GGC", 61: "CAA"}),
    "TP53": ("chr17", "-", 393, {1: "ATG", 72: "CCC", 175: "CGC", 248: "CGG", 273: "CGT"}),
}
UTR5, UTR3, GAP = 60, 90, 1000
CONTIGS: dict[str, int] = {}


def layout(rng: random.Random) -> dict:
    """Exon/CDS layout in genomic coordinates (ascending), UTRs on the correct side for each strand."""
    cursor: dict[str, int] = {}
    out = {}
    for sym, (contig, strand, aa, over) in PANEL.items():
        cds_len = (aa + 1) * 3  # + stop codon
        n_ex = max(3, cds_len // 200)
        base, rem = divmod(cds_len, n_ex)
        lens = [base + (rem if i == n_ex - 1 else 0) for i in range(n_ex)]  # transcript order
        pieces = []
        for i, ln in enumerate(lens):
            first, last = i == 0, i == n_ex - 1
            u5, u3 = (UTR5 if first else 0), (UTR3 if last else 0)
            pieces.append((u5, ln, u3) if strand == "+" else (u3, ln, u5))  # (left utr, cds, right utr) in genomic orientation
        if strand == "-":
            pieces.reverse()
        pos = cursor.get(contig, 600)
        exons, cds = [], []
        for left, ln, right in pieces:
            s = pos
            cs, ce = s + left, s + left + ln - 1
            exons.append((s, ce + right))
            cds.append((cs, ce))
            pos = ce + right + rng.randint(260, 520) + 1
        cursor[contig] = exons[-1][1] + GAP
        CONTIGS[contig] = max(CONTIGS.get(contig, 0), exons[-1][1] + 500)
        out[sym] = dict(contig=contig, strand=strand, exons=exons, cds=cds, over=over)
    return out


def build(rng: random.Random):
    spec = layout(rng)
    genes = {s: S.Gene(s, d, rng) for s, d in spec.items()}
    seqs = {c: [rng.choice("ACGT") for _ in range(n)] for c, n in CONTIGS.items()}
    for g in genes.values():
        s = seqs[g.contig]
        plus = g.cds if g.strand == "+" else S.rc(g.cds)
        off = 0
        for a, b in g.d["cds"]:
            s[a - 1:b] = list(plus[off:off + b - a + 1])
            off += b - a + 1
        ex = g.d["exons"]
        for (_, b1), (a2, _) in zip(ex, ex[1:], strict=False):  # introns: GT..AG in transcript orientation
            lo, hi = b1 + 1, a2 - 1
            if g.strand == "+":
                s[lo - 1:lo + 1], s[hi - 2:hi] = list("GT"), list("AG")
            else:
                s[lo - 1:lo + 1], s[hi - 2:hi] = list("CT"), list("AC")
    return genes, {c: "".join(v) for c, v in seqs.items()}


HOT = {  # name -> (gene, c. position, expected ref base, alt base on the transcript, consequence, protein change)
    "tp53_r175h": ("TP53", 524, "G", "A", "missense_variant", "p.Arg175His"), "tp53_r248q": ("TP53", 743, "G", "A", "missense_variant", "p.Arg248Gln"),
    "tp53_r273h": ("TP53", 818, "G", "A", "missense_variant", "p.Arg273His"), "tp53_p72r": ("TP53", 215, "C", "G", "missense_variant", "p.Pro72Arg"),
    "kras_g12c": ("KRAS", 34, "G", "T", "missense_variant", "p.Gly12Cys"), "kras_g12d": ("KRAS", 35, "G", "A", "missense_variant", "p.Gly12Asp"),
    "kras_q61h": ("KRAS", 183, "A", "C", "missense_variant", "p.Gln61His"), "nras_q61r": ("NRAS", 182, "A", "G", "missense_variant", "p.Gln61Arg"),
    "braf_v600e": ("BRAF", 1799, "T", "A", "missense_variant", "p.Val600Glu"), "egfr_l858r": ("EGFR", 2573, "T", "G", "missense_variant", "p.Leu858Arg"),
    "egfr_t790m": ("EGFR", 2369, "C", "T", "missense_variant", "p.Thr790Met"), "egfr_r521k": ("EGFR", 1562, "G", "A", "missense_variant", "p.Arg521Lys"),
    "pik3ca_e545k": ("PIK3CA", 1633, "G", "A", "missense_variant", "p.Glu545Lys"), "pik3ca_h1047r": ("PIK3CA", 3140, "A", "G", "missense_variant", "p.His1047Arg"),
    "pten_r130x": ("PTEN", 388, "C", "T", "stop_gained", "p.Arg130Ter"), "idh1_r132h": ("IDH1", 395, "G", "A", "missense_variant", "p.Arg132His"),
}


def design(genes, seqs):
    D: dict[str, dict] = {}
    at = lambda c, p: seqs[c][p - 1]  # noqa: E731
    used: set[tuple[str, int]] = set()

    def put(name, g, pos, ref, alt, cons, hc, hp, kpos=None, kref=None, kalt=None, **kw):
        D[name] = dict(gene=g.sym, contig=g.contig, pos=pos, ref=ref, alt=alt, key_pos=kpos or pos, key_ref=kref or ref, key_alt=kalt or alt, consequence=cons, hgvs_c=hc, hgvs_p=hp, **kw)

    for name, (sym, k, rb, ab, cons, hp) in HOT.items():
        g = genes[sym]
        assert g.cds[k - 1] == rb, (name, g.cds[k - 1])
        codon_i = (k - 1) // 3
        new = g.cds[:k - 1] + ab + g.cds[k:]
        a0, a1 = S.CODE[g.cds[codon_i * 3:codon_i * 3 + 3]], S.CODE[new[codon_i * 3:codon_i * 3 + 3]]  # independent check of the real protein change
        assert hp == f"p.{S.A3[a0]}{codon_i + 1}{S.A3[a1]}", (name, hp)
        gp = g.cds_to_genomic(k)
        ref = at(g.contig, gp)
        assert ref == g.plus_base(k)
        alt = ab if g.strand == "+" else ab.translate(S.COMP)
        put(name, g, gp, ref, alt, cons, f"c.{k}{rb}>{ab}", hp)
        used.add((g.contig, gp))
    g = genes["EGFR"]  # exon 19 deletion c.2236_2250del (+ strand): codons 746-750 = GAA TTA AGA GAA GCA, flanked by AAG and ACA so it cannot shift
    assert g.cds[2235:2250] == "GAATTAAGAGAAGCA" and g.cds[2234] == "G" and g.cds[2250] == "A"
    a, b = g.cds_to_genomic(2235), g.cds_to_genomic(2250)
    put("egfr_ex19del", g, a, seqs["chr7"][a - 1:b], seqs["chr7"][a - 1], "inframe_deletion", "c.2236_2250del", "p.Glu746_Ala750del")
    g = genes["PTEN"]  # c.800del of the C in codon 267 (GCA), neighbours G and A: unambiguous
    assert g.cds[798:801] == "GCA"
    a, b = g.cds_to_genomic(799), g.cds_to_genomic(800)
    new = g.cds[:799] + g.cds[800:]
    rp, ap = S.translate(g.cds), S.translate(new)
    i = next(i for i in range(min(len(rp), len(ap))) if rp[i] != ap[i])
    put("pten_fs", g, a, seqs["chr10"][a - 1:b], seqs["chr10"][a - 1], "frameshift_variant", "c.800del", None, hgvs_p_prefix=f"p.{S.A3[rp[i]]}{i + 1}")
    # passenger pool: deterministic synonymous / missense / intronic variants in every gene (never at hotspot or indel codons)
    r2 = random.Random(SEED + 1)
    for sym, g in genes.items():
        n = len(g.codons)
        avoid = {c + d for c in g.d["over"] for d in range(-3, 4)}
        cand = [i for i in range(2, n - 1) if i not in avoid]
        r2.shuffle(cand)
        syn = mis = 0
        for ci in cand:
            cod = g.codons[ci - 1]
            if syn < 3:
                alts = [b for b in "ACGT" if b != cod[2] and S.CODE[cod[:2] + b] == S.CODE[cod]]
                kind, pos_in, alt_b, cons = "syn", 2, (alts[0] if alts else None), "synonymous_variant"
            elif mis < 3:
                alts = [b for b in "ACGT" if b != cod[0] and S.CODE[b + cod[1:]] not in (S.CODE[cod], "*")]
                kind, pos_in, alt_b, cons = "mis", 0, (alts[0] if alts else None), "missense_variant"
            else:
                break
            if alt_b is None:
                continue
            k = (ci - 1) * 3 + pos_in + 1
            gp = g.cds_to_genomic(k)
            if (g.contig, gp) in used:
                continue
            used.add((g.contig, gp))
            new = cod[:pos_in] + alt_b + cod[pos_in + 1:]
            a0, a1 = S.A3[S.CODE[cod]], S.A3[S.CODE[new]]
            ref = at(g.contig, gp)
            alt = alt_b if g.strand == "+" else alt_b.translate(S.COMP)
            hp = f"p.{a0}{ci}=" if kind == "syn" else f"p.{a0}{ci}{a1}"
            idx = (syn if kind == "syn" else mis) + 1
            put(f"{sym.lower()}_{kind}{idx}", g, gp, ref, alt, cons, f"c.{k}{cod[pos_in]}>{alt_b}", hp, passenger=True)
            syn, mis = (syn + 1, mis) if kind == "syn" else (syn, mis + 1)
        ex = g.d["exons"]
        for j in range(1, 3):  # intronic SNVs 40 bp into introns 1 and 2
            lo = ex[j - 1][1] + 41
            if lo < ex[j][0] - 5:
                r = at(g.contig, lo)
                put(f"{sym.lower()}_intron{j}", g, lo, r, S.alt_of(r), "intron_variant", None, None, passenger=True)
    return D


def header(samples, caller):
    h = ["##fileformat=VCFv4.2", f"##source={caller} (SYNTHETIC DEMONSTRATION DATA - fictional)", f"##reference={ASSEMBLY} (generated compact genome; not GRCh38)"]
    h += [f"##contig=<ID={c},length={n},assembly={ASSEMBLY}>" for c, n in CONTIGS.items()]
    h += ['##FILTER=<ID=PASS,Description="All filters passed">', '##FILTER=<ID=weak_evidence,Description="Mutation does not meet likelihood threshold">',
          '##FILTER=<ID=strand_bias,Description="Evidence for alt allele comes from one read direction only">', '##FILTER=<ID=map_qual,Description="Ref and alt reads have inconsistent mapping qualities">',
          '##INFO=<ID=DP,Number=1,Type=Integer,Description="Total depth">', '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">',
          '##FORMAT=<ID=AD,Number=R,Type=Integer,Description="Allelic depths">', '##FORMAT=<ID=DP,Number=1,Type=Integer,Description="Read depth">',
          "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\t" + "\t".join(samples)]
    return h


def vaf(dp, f, gt="0/1"):
    a = round(dp * f)
    return S.sc(dp - a, a, gt)


def hom_ref(dp):
    return S.sc(dp, 0, "0/0")


def taker(D, seed):
    """Per-sample passenger selection: a seeded shuffle of the coding passenger pool, consumed without repeats."""
    names = sorted(n for n, v in D.items() if v.get("passenger") and not n.endswith(("intron1", "intron2")))
    random.Random(SEED + seed).shuffle(names)
    return lambda k: [names.pop() for _ in range(k)]


def samples_spec(D, genes):
    rare = "egfr_mis3"  # a rare germline missense (also present in the gnomAD-style snapshot at low frequency)
    t1, t2, t3, t4, t5 = (taker(D, i) for i in range(1, 6))
    x = lambda t, n: [t(1)[0] for _ in range(n)]  # noqa: E731
    luad1 = t1(7)
    luad1_f = x(t1, 3)
    luad2, luad2_f = t2(5), t2(1)[0]
    crc, crc_f = t3(10), x(t3, 2)
    mel, mel_f = t4(20), x(t4, 2)
    gli = t5(4)
    luad1 = [n for n in luad1 if n != rare]
    return {
        "luad_0142_tumor_normal": dict(
            caller="Mutect2 2.2.0", samples=("LUAD-0142-T1", "LUAD-0142-N"), case="CASE-LUAD-0142", tumor="Lung adenocarcinoma", doid="DOID:3910", callable=1_200_000, dp=(410, 240),
            rows=[("egfr_l858r", "PASS", vaf(412, .41), hom_ref(236)), ("tp53_r273h", "PASS", vaf(388, .46), hom_ref(251)), ("tp53_p72r", "PASS", vaf(402, .50), vaf(244, .49)),
                  ("egfr_r521k", "PASS", vaf(377, .47), vaf(230, .52)), (rare, "PASS", vaf(360, .52), vaf(228, .50))] + [(n, "PASS", vaf(300 + 11 * i, .16 + .03 * (i % 6)), hom_ref(220)) for i, n in enumerate(luad1)]
            + [(luad1_f[0], "weak_evidence", vaf(190, .04), hom_ref(200)), (luad1_f[1], "strand_bias", vaf(262, .11), hom_ref(210)), (luad1_f[2], "map_qual", vaf(240, .08), hom_ref(205))]),
        "luad_0142_relapse_tumor_only": dict(
            caller="Mutect2 2.2.0", samples=("LUAD-0142-T2",), case="CASE-LUAD-0142", tumor="Lung adenocarcinoma", doid="DOID:3910", callable=1_200_000, dp=(380,),
            rows=[("egfr_l858r", "PASS", vaf(395, .33)), ("egfr_t790m", "PASS", vaf(371, .29)), ("tp53_r273h", "PASS", vaf(402, .38)), ("tp53_p72r", "PASS", vaf(399, .50)),
                  ("egfr_r521k", "PASS", vaf(351, .48))] + [(n, "PASS", vaf(280 + 9 * i, .14 + .03 * (i % 5))) for i, n in enumerate(luad2)] + [(luad2_f, "weak_evidence", vaf(170, .05))]),
        "crc_0087_tumor_only": dict(
            caller="Mutect2 2.2.0", samples=("CRC-0087-T",), case="CASE-CRC-0087", tumor="Colorectal cancer", doid="DOID:9256", callable=1_000_000, dp=(350,),
            rows=[("kras_g12d", "PASS", vaf(344, .36)), ("tp53_r248q", "PASS", vaf(331, .52)), ("pik3ca_e545k", "PASS", vaf(358, .21)), ("pten_r130x", "PASS", vaf(340, .30)),
                  ("tp53_p72r", "PASS", vaf(362, .50))] + [(n, "PASS", vaf(270 + 7 * i, .13 + .03 * (i % 7))) for i, n in enumerate(crc)] + [(crc_f[0], "strand_bias", vaf(255, .10)), (crc_f[1], "weak_evidence", vaf(201, .04))]),
        "melanoma_0031_tumor_only": dict(
            caller="Mutect2 2.2.0", samples=("MEL-0031-T",), case="CASE-MEL-0031", tumor="Melanoma", doid="DOID:1909", callable=1_000_000, dp=(420,),
            rows=[("braf_v600e", "PASS", vaf(433, .44)), ("tp53_r175h", "PASS", vaf(417, .37)), ("pten_fs", "PASS", vaf(402, .28))] + [(n, "PASS", vaf(300 + 5 * i, .12 + .02 * (i % 9))) for i, n in enumerate(mel)]
            + [(mel_f[0], "map_qual", vaf(262, .09)), (mel_f[1], "weak_evidence", vaf(188, .04))]),
        "glioma_0019_tumor_only": dict(
            caller="Mutect2 2.2.0", samples=("GLI-0019-T",), case="CASE-GLI-0019", tumor="Glioma", doid="DOID:3070", callable=1_000_000, dp=(310,),
            rows=[("idh1_r132h", "PASS", vaf(318, .43)), ("tp53_r273h", "PASS", vaf(305, .55)), ("tp53_p72r", "PASS", vaf(311, .50))] + [(n, "PASS", vaf(240 + 8 * i, .2 + .02 * i)) for i, n in enumerate(gli)]),
    }


def write_vcfs(out: Path, D, genes):
    v = out / "vcf"
    v.mkdir(parents=True, exist_ok=True)
    spec = samples_spec(D, genes)
    for fname, sp in spec.items():
        seen, rows = set(), []
        for name, filt, *cols in sp["rows"]:
            assert name not in seen, (fname, name)
            seen.add(name)
            rows.append((D[name]["contig"], D[name]["pos"], S.row(D[name], filt=filt, qual=100 if filt == "PASS" else 30, cols=cols)))
        rows.sort(key=lambda t: (list(CONTIGS).index(t[0]), t[1]))
        (v / f"{fname}.vcf").write_text("\n".join(header(sp["samples"], sp["caller"]) + [r[2] for r in rows]) + "\n")
    return spec


def write_reference(out: Path, genes, seqs):
    r = out / "reference"
    r.mkdir(parents=True, exist_ok=True)
    (r / "onco_demo_panel_1.fa.fai").unlink(missing_ok=True)
    with open(r / "onco_demo_panel_1.fa", "w") as fh:
        for c, s in seqs.items():
            fh.write(f">{c} {ASSEMBLY} synthetic\n")
            fh.writelines(s[i:i + 60] + "\n" for i in range(0, len(s), 60))
    a = out / "annotation"
    a.mkdir(exist_ok=True)
    lines = ["##gff-version 3", f"# GENERATED gene model for {ASSEMBLY}: real gene symbols/strands/protein lengths, generated exon layout"]
    for i, (sym, g) in enumerate(genes.items(), 1):
        ex = g.d["exons"]
        gs, ge = ex[0][0], ex[-1][1]
        gid, tid = f"DEMOG{i:04d}", f"DEMOT{i:04d}.1"
        lines.append(f"{g.contig}\tonco_demo_panel\tgene\t{gs}\t{ge}\t.\t{g.strand}\t.\tID=gene:{gid};Name={sym};biotype=protein_coding")
        lines.append(f"{g.contig}\tonco_demo_panel\tmRNA\t{gs}\t{ge}\t.\t{g.strand}\t.\tID=transcript:{tid};Parent=gene:{gid};Name={sym}-201;biotype=protein_coding;tag=Ensembl_canonical")
        lines += [f"{g.contig}\tonco_demo_panel\texon\t{s}\t{e}\t.\t{g.strand}\t.\tParent=transcript:{tid}" for s, e in ex]
        lines += [f"{g.contig}\tonco_demo_panel\tCDS\t{s}\t{e}\t.\t{g.strand}\t0\tParent=transcript:{tid}" for s, e in g.d["cds"]]
    (a / "onco_demo_panel_genes.gff3").write_text("\n".join(lines) + "\n")


CLINVAR = [  # name, classification, review status, condition
    ("tp53_r175h", "Pathogenic", "reviewed_by_expert_panel", "Li-Fraumeni_syndrome"), ("tp53_r248q", "Pathogenic", "reviewed_by_expert_panel", "Li-Fraumeni_syndrome"),
    ("tp53_r273h", "Pathogenic", "reviewed_by_expert_panel", "Li-Fraumeni_syndrome"), ("tp53_p72r", "Benign", "criteria_provided,_multiple_submitters,_no_conflicts", "not_specified"),
    ("kras_g12c", "Pathogenic", "criteria_provided,_multiple_submitters,_no_conflicts", "RASopathy"), ("kras_g12d", "Pathogenic", "criteria_provided,_multiple_submitters,_no_conflicts", "RASopathy"),
    ("kras_q61h", "Pathogenic", "criteria_provided,_single_submitter", "RASopathy"), ("nras_q61r", "Pathogenic", "criteria_provided,_single_submitter", "RASopathy"),
    ("braf_v600e", "Pathogenic", "criteria_provided,_multiple_submitters,_no_conflicts", "Cardiofaciocutaneous_syndrome"),
    ("egfr_l858r", "Pathogenic", "criteria_provided,_multiple_submitters,_no_conflicts", "Lung_cancer_susceptibility"), ("egfr_t790m", "Pathogenic", "criteria_provided,_single_submitter", "Lung_cancer_susceptibility"),
    ("egfr_ex19del", "Pathogenic", "criteria_provided,_multiple_submitters,_no_conflicts", "Lung_cancer_susceptibility"), ("egfr_r521k", "Likely_benign", "criteria_provided,_single_submitter", "not_specified"),
    ("pik3ca_e545k", "Pathogenic", "criteria_provided,_multiple_submitters,_no_conflicts", "PIK3CA-related_overgrowth_spectrum"), ("pik3ca_h1047r", "Pathogenic", "criteria_provided,_multiple_submitters,_no_conflicts", "PIK3CA-related_overgrowth_spectrum"),
    ("pten_r130x", "Pathogenic", "reviewed_by_expert_panel", "PTEN_hamartoma_tumor_syndrome"), ("pten_fs", "Pathogenic", "criteria_provided,_single_submitter", "PTEN_hamartoma_tumor_syndrome"),
    ("idh1_r132h", "Pathogenic", "criteria_provided,_single_submitter", "Ollier_disease"), ("egfr_mis3", "Uncertain_significance", "criteria_provided,_single_submitter", "not_provided"),
]
GNOMAD = [("tp53_p72r", 0.67, 100500, 150000, 33000), ("egfr_r521k", 0.29, 43500, 150000, 6100), ("tp53_r175h", 0.000013, 2, 150000, 0), ("tp53_r273h", 0.000027, 4, 150000, 0),
          ("egfr_mis3", 0.0031, 465, 150000, 2), ("pik3ca_syn1", 0.18, 27000, 150000, 2400), ("braf_syn1", 0.09, 13500, 150000, 600), ("pten_syn1", 0.24, 36000, 150000, 4200)]
# (variant name for coordinates, civic variant label)
CIVIC_VARS = [("egfr_l858r", "L858R"), ("egfr_t790m", "T790M"), ("egfr_ex19del", "E746_A750del"), ("kras_g12c", "G12C"), ("kras_g12d", "G12D"), ("kras_q61h", "Q61H"), ("nras_q61r", "Q61R"),
              ("braf_v600e", "V600E"), ("pik3ca_e545k", "E545K"), ("pik3ca_h1047r", "H1047R"), ("pten_r130x", "R130*"), ("idh1_r132h", "R132H"), ("tp53_r175h", "R175H"),
              ("tp53_r248q", "R248Q"), ("tp53_r273h", "R273H")]
LUAD, NSCLC, CRC, MEL, BRCA, GLIOMA, AML = ("Lung Adenocarcinoma", "DOID:3910"), ("Lung Non-small Cell Carcinoma", "DOID:3908"), ("Colorectal Cancer", "DOID:9256"), ("Melanoma", "DOID:1909"), \
    ("Breast Cancer", "DOID:1612"), ("Glioma", "DOID:3070"), ("Acute Myeloid Leukemia", "DOID:9119")
SENS, RES, POOR, BETTER = "SENSITIVITYRESPONSE", "RESISTANCE", "POOR_OUTCOME", "BETTER_OUTCOME"
CIVIC_EV = [  # variant label, disease, therapy, type, level, significance
    ("L858R", LUAD, "Erlotinib", "PREDICTIVE", "A", SENS), ("L858R", LUAD, "Osimertinib", "PREDICTIVE", "A", SENS), ("E746_A750del", LUAD, "Gefitinib", "PREDICTIVE", "A", SENS),
    ("E746_A750del", LUAD, "Osimertinib", "PREDICTIVE", "A", SENS), ("T790M", LUAD, "Gefitinib", "PREDICTIVE", "B", RES), ("T790M", LUAD, "Osimertinib", "PREDICTIVE", "A", SENS),
    ("G12C", NSCLC, "Sotorasib", "PREDICTIVE", "A", SENS), ("G12D", CRC, "Cetuximab", "PREDICTIVE", "A", RES), ("G12D", CRC, "Panitumumab", "PREDICTIVE", "A", RES),
    ("Q61H", CRC, "Cetuximab", "PREDICTIVE", "B", RES), ("Q61R", CRC, "Cetuximab", "PREDICTIVE", "B", RES), ("Q61R", MEL, "Binimetinib", "PREDICTIVE", "C", SENS),
    ("V600E", MEL, "Vemurafenib", "PREDICTIVE", "A", SENS), ("V600E", MEL, "Dabrafenib", "PREDICTIVE", "A", SENS), ("V600E", CRC, "Encorafenib", "PREDICTIVE", "A", SENS),
    ("E545K", BRCA, "Alpelisib", "PREDICTIVE", "A", SENS), ("H1047R", BRCA, "Alpelisib", "PREDICTIVE", "A", SENS), ("R130*", BRCA, "Capivasertib", "PREDICTIVE", "B", SENS),
    ("R132H", GLIOMA, "Vorasidenib", "PREDICTIVE", "A", SENS), ("R132H", GLIOMA, "", "PROGNOSTIC", "B", BETTER), ("R132H", GLIOMA, "", "DIAGNOSTIC", "B", "POSITIVE"),
    ("R132H", AML, "Ivosidenib", "PREDICTIVE", "A", SENS), ("R273H", LUAD, "", "PROGNOSTIC", "C", POOR), ("R248Q", CRC, "", "PROGNOSTIC", "C", POOR), ("R175H", MEL, "", "PROGNOSTIC", "D", POOR),
]


def write_evidence(out: Path, D):
    e = out / "evidence"
    e.mkdir(parents=True, exist_ok=True)

    def vrow(n, vid, extra):
        d = D[n]
        return f"{d['contig']}\t{d['key_pos']}\t{vid}\t{d['key_ref']}\t{d['key_alt']}\t.\t.\t{extra}"

    contigs = [f"##contig=<ID={c},length={n}>" for c, n in CONTIGS.items()]
    hdr = lambda src, extra: ["##fileformat=VCFv4.2", f"##source={src}", "##fileDate=2026-12-01", f"##reference={ASSEMBLY}", *extra, *contigs]  # noqa: E731
    cv = hdr("ClinVar-format ILLUSTRATIVE snapshot (not an official ClinVar release)", [
        '##INFO=<ID=CLNSIG,Number=.,Type=String,Description="Clinical significance">', '##INFO=<ID=CLNREVSTAT,Number=.,Type=String,Description="Review status">',
        '##INFO=<ID=CLNDN,Number=.,Type=String,Description="Condition names">', '##INFO=<ID=ALLELEID,Number=1,Type=Integer,Description="Allele ID">',
        '##INFO=<ID=GENEINFO,Number=1,Type=String,Description="Gene">']) + ["#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO"]
    rows = []
    for i, (n, sig, rev, dn) in enumerate(x for x in CLINVAR if x[1]):
        gene = D[n]["gene"]
        rows.append((list(CONTIGS).index(D[n]["contig"]), D[n]["key_pos"], vrow(n, f"DEMO-CV-{i + 1:04d}", f"ALLELEID={8000001 + i};CLNSIG={sig};CLNREVSTAT={rev};CLNDN={dn};GENEINFO={gene}:0")))
    (e / "clinvar_demo_panel.vcf").write_text("\n".join(cv + [r[2] for r in sorted(rows)]) + "\n")
    gn = hdr("gnomAD-format ILLUSTRATIVE snapshot (approximate frequencies; not an official gnomAD release)", [
        '##INFO=<ID=AF,Number=A,Type=Float,Description="Alt allele frequency">', '##INFO=<ID=AC,Number=A,Type=Integer,Description="Alt allele count">', '##INFO=<ID=AN,Number=1,Type=Integer,Description="Total alleles">',
        '##INFO=<ID=nhomalt,Number=A,Type=Integer,Description="Homozygotes">', '##INFO=<ID=AF_grpmax,Number=A,Type=Float,Description="Max group AF">']) + ["#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO"]
    rows = [(list(CONTIGS).index(D[n]["contig"]), D[n]["key_pos"], vrow(n, ".", f"AF={af};AC={ac};AN={an};nhomalt={nh};AF_grpmax={min(1.0, af * 1.25):.6g}")) for n, af, ac, an, nh in GNOMAD if n in D]
    (e / "gnomad_demo_panel.vcf").write_text("\n".join(gn + [r[2] for r in sorted(rows)]) + "\n")
    vl = ["variant_id\tgene\tvariant_name\tchromosome\tstart\tstop\treference_bases\tvariant_bases\treference_build\tvariant_civic_url"]
    ids = {}
    for i, (n, label) in enumerate(CIVIC_VARS, 1):
        d = D[n]
        ids[label] = i
        vl.append(f"{i}\t{d['gene']}\t{label}\t{d['contig']}\t{d['key_pos']}\t{d['key_pos'] + len(d['key_ref']) - 1}\t{d['key_ref']}\t{d['key_alt']}\t{ASSEMBLY}\tdemo://civic-illustrative/variants/{i}")
    (e / "civic_variants.tsv").write_text("\n".join(vl) + "\n")
    el = ["evidence_id\tvariant_id\tdisease\tdoid\ttherapies\ttherapy_interaction_type\tevidence_type\tevidence_direction\tevidence_level\tsignificance\tevidence_statement\tcitation\tevidence_status\tvariant_origin\tlast_review_date\tevidence_civic_url"]
    for j, (label, (dis, doid), thr, typ, lvl, sig) in enumerate(CIVIC_EV):
        eid = 8001 + j
        el.append(f"{eid}\t{ids[label]}\t{dis}\t{doid}\t{thr}\t\t{typ}\tSUPPORTS\t{lvl}\t{sig}\t{NOTE}\tILLUSTRATIVE (no citation)\taccepted\tSOMATIC\t2026-12-01\tdemo://civic-illustrative/evidence/{eid}")
    (e / "civic_evidence.tsv").write_text("\n".join(el) + "\n")


COHORT = [("TP53", "p.R175H", "Missense_Mutation", 6), ("TP53", "p.R248Q", "Missense_Mutation", 7), ("TP53", "p.R273H", "Missense_Mutation", 6), ("TP53", "p.R282W", "Missense_Mutation", 3),
          ("TP53", "p.Q331*", "Nonsense_Mutation", 4), ("TP53", "p.G245S", "Missense_Mutation", 4), ("TP53", "p.R158L", "Missense_Mutation", 3), ("TP53", "p.Y220C", "Missense_Mutation", 3),
          ("KRAS", "p.G12C", "Missense_Mutation", 7), ("KRAS", "p.G12D", "Missense_Mutation", 9), ("KRAS", "p.G12V", "Missense_Mutation", 5), ("KRAS", "p.Q61H", "Missense_Mutation", 2),
          ("EGFR", "p.L858R", "Missense_Mutation", 8), ("EGFR", "p.E746_A750del", "In_Frame_Del", 6), ("EGFR", "p.T790M", "Missense_Mutation", 2),
          ("BRAF", "p.V600E", "Missense_Mutation", 12), ("PIK3CA", "p.E545K", "Missense_Mutation", 7), ("PIK3CA", "p.H1047R", "Missense_Mutation", 9), ("PIK3CA", "p.E542K", "Missense_Mutation", 3),
          ("PTEN", "p.R130*", "Nonsense_Mutation", 4), ("PTEN", "p.R130Q", "Missense_Mutation", 3), ("PTEN", "p.R233*", "Nonsense_Mutation", 3), ("NRAS", "p.Q61R", "Missense_Mutation", 4),
          ("NRAS", "p.Q61K", "Missense_Mutation", 2), ("IDH1", "p.R132H", "Missense_Mutation", 7)]


def write_cohort(out: Path):
    c = out / "cohort" / "demo_panel_cohort"
    c.mkdir(parents=True, exist_ok=True)
    n = 120
    samples = [f"DEMO-COH-{i:03d}" for i in range(1, n + 1)]
    types = ["Lung adenocarcinoma", "Colorectal cancer", "Melanoma", "Glioma", "Breast cancer"]
    (c / "meta_study.txt").write_text(f"type_of_cancer: mixed\ncancer_study_identifier: demo_panel_cohort\nname: Demo panel cohort (fictional frequencies)\ndescription: GENERATED cohort of {n} fictional samples; frequencies are illustrative\nreference_genome: {ASSEMBLY}\n")
    (c / "data_clinical_sample.txt").write_text("#Patient Identifier\tSample Identifier\tCancer Type\n#Patient\tSample\tSample\n#STRING\tSTRING\tSTRING\n#1\t1\t1\nPATIENT_ID\tSAMPLE_ID\tCANCER_TYPE\n"
                                                + "".join(f"DP{i:03d}\t{s}\t{types[i % 5]}\n" for i, s in enumerate(samples, 1)))
    muts = ["Hugo_Symbol\tTumor_Sample_Barcode\tHGVSp_Short\tVariant_Classification\tNCBI_Build"]
    rng = random.Random(SEED + 2)
    for gene, hp, cls, cnt in COHORT:
        for s in rng.sample(samples, cnt):
            muts.append(f"{gene}\t{s}\t{hp}\t{cls}\t{ASSEMBLY}")
    (c / "data_mutations.txt").write_text("\n".join(muts) + "\n")
    (c / "cases_sequenced.txt").write_text("cancer_study_identifier: demo_panel_cohort\nstable_id: demo_panel_cohort_sequenced\ncase_list_ids: " + "\t".join(samples) + "\n")


README = """# OncoInterpret demo panel (generated)

A **generated** compact genome (`{asm}`) with eight real cancer-gene symbols (TP53, KRAS, NRAS, BRAF, EGFR, PIK3CA, PTEN, IDH1), their real strands and protein lengths, and the
real hotspot codons (e.g. TP53 p.Arg175His, KRAS p.Gly12Cys, BRAF p.Val600Glu, EGFR p.Leu858Arg / p.Glu746_Ala750del / p.Thr790Met, PIK3CA p.His1047Arg, IDH1 p.Arg132His).

**What is real and what is not**
- Real: gene symbols, strands, protein lengths, hotspot protein changes, well-known drug associations used as the basis of the illustrative evidence.
- Generated: the DNA sequence, all coordinates (this is **not** GRCh38), exon layout, every VCF, and the cohort.
- Illustrative: the ClinVar-, gnomAD- and CIViC-format records were written from widely known public knowledge for software demonstration. They are **not** official releases
  (IDs are `DEMO-*`), frequencies are approximate, and nothing here has been validated. Verify against the live sources before any real use.
- No real patient data. Research use only; not for clinical decision-making.

## Samples (case code, sample, VCF column, reference build `{asm}`, callable bases)
| VCF | Case | Samples | Tumor type / DOID | Callable bases |
|---|---|---|---|---|
{rows}

Register the files in the app under reference build `{asm}`. Regenerate everything with `python scripts/make_demo_panel.py`.
"""


def main(out: Path) -> None:
    rng = random.Random(SEED)
    genes, seqs = build(rng)
    D = design(genes, seqs)
    out.mkdir(parents=True, exist_ok=True)
    write_reference(out, genes, seqs)
    spec = write_vcfs(out, D, genes)
    write_evidence(out, D)
    write_cohort(out)
    rows = "\n".join(f"| `{f}.vcf` | {s['case']} | {', '.join(s['samples'])} | {s['tumor']} / {s['doid']} | {s['callable']:,} |" for f, s in spec.items())
    (out / "README.md").write_text(README.format(asm=ASSEMBLY, rows=rows))
    exp = {"assembly": ASSEMBLY, "design_note": "Truths derived from the codon-level design in make_demo_panel.py, independent of pipeline output.",
           "variants": {k: {kk: vv for kk, vv in v.items() if kk != "passenger"} for k, v in D.items()}, "cds": {s: g.cds for s, g in genes.items()},
           "samples": {f: {k: (list(v) if isinstance(v, tuple) else v) for k, v in s.items() if k not in ("rows", "dp")} for f, s in spec.items()}}
    (out / "expected.json").write_text(json.dumps(exp, indent=1, sort_keys=True) + "\n")
    files = sorted(p for p in out.rglob("*") if p.is_file() and p.name not in {"manifest.yaml", "expected.json"} and not p.name.endswith(".fai"))
    lines = ["# DEMO PANEL manifest (generated by scripts/make_demo_panel.py; do not edit by hand)", "dataset: oncointerpret-demo-panel", "provider: OncoInterpret project (generated)", f"version: {RELEASE}",
             f"assembly: {ASSEMBLY}", f"download_date: '{RETRIEVED}'  # generation timestamp (fixed for reproducibility)", "license: CC0-1.0 (generated data, no third-party content)",
             "intended_use: software demonstration only; real gene symbols with generated sequence and illustrative evidence; NO real patient or database records",
             "known_limitations: not GRCh38; illustrative evidence; tiny genome", f"seed: {SEED}", "files:"]
    lines += [f"  - path: {p.relative_to(out).as_posix()}\n    sha256: {S.sha(p)}\n    bytes: {p.stat().st_size}" for p in files]
    (out / "manifest.yaml").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "datasets" / "demo_panel"))
    main(Path(ap.parse_args().out))
    print("demo panel dataset written")
