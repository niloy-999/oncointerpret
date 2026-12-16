#!/usr/bin/env python3
"""Real-data test case: a public TCGA tumor/normal case on the real GRCh38 reference (stdlib only; needs `curl` for the big downloads).

  python scripts/real_case.py fetch    [--dir datasets/real] [--project TCGA-SKCM] [--candidates 25]
  python scripts/real_case.py prepare  [--dir datasets/real]
  python scripts/real_case.py run      [--dir datasets/real] [--out real_case_output]

fetch    downloads Ensembl GRCh38 (FASTA + GFF3), the ClinVar GRCh38 VCF and a handful of OPEN-ACCESS TCGA "masked somatic mutation" MAF files from the GDC.
prepare  restricts everything to a panel of ~80 cancer genes (like a targeted panel), converts the best MAF to a VCF with tumor and normal columns,
         and computes the panel's coding territory (used as the TMB denominator).
run      runs the OncoInterpret pipeline on it and writes the report (HTML/PDF/CSV/JSON).
Data terms: TCGA open-access data (cite TCGA / GDC), Ensembl (open), ClinVar (NCBI policies). Research use only; not clinical.
"""
from __future__ import annotations

import argparse
import gzip
import json
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

ENSEMBL = "112"
URLS = {
    "fasta": f"https://ftp.ensembl.org/pub/release-{ENSEMBL}/fasta/homo_sapiens/dna/Homo_sapiens.GRCh38.dna.primary_assembly.fa.gz",
    "gff3": f"https://ftp.ensembl.org/pub/release-{ENSEMBL}/gff3/homo_sapiens/Homo_sapiens.GRCh38.{ENSEMBL}.gff3.gz",
    "clinvar": "https://ftp.ncbi.nlm.nih.gov/pub/clinvar/vcf_GRCh38/clinvar.vcf.gz",
}
GDC = "https://api.gdc.cancer.gov"
PANEL = ("TP53 KRAS NRAS HRAS BRAF EGFR ERBB2 ERBB3 MET ALK ROS1 RET KIT PDGFRA FGFR1 FGFR2 FGFR3 PIK3CA PIK3R1 PTEN AKT1 MTOR TSC1 TSC2 STK11 APC CTNNB1 SMAD4 SMAD2 FBXW7 CDKN2A CDK4 CDK6 "
         "CCND1 RB1 MYC NF1 NF2 ARID1A ARID1B SMARCA4 BRCA1 BRCA2 ATM ATR CHEK2 PALB2 RAD51C RAD51D MLH1 MSH2 MSH6 PMS2 POLE IDH1 IDH2 VHL KEAP1 NFE2L2 GNAS GNAQ GNA11 CIC FUBP1 ATRX "
         "DNMT3A TET2 NOTCH1 NOTCH2 KMT2D KMT2C CREBBP EP300 MAP2K1 MAP2K2 AR ESR1 FLT3 NPM1 JAK2").split()
HOTSPOTS = {("BRAF", "p.V600E"), ("KRAS", "p.G12C"), ("KRAS", "p.G12D"), ("KRAS", "p.G12V"), ("KRAS", "p.G13D"), ("KRAS", "p.Q61H"), ("NRAS", "p.Q61R"), ("NRAS", "p.Q61K"),
            ("EGFR", "p.L858R"), ("PIK3CA", "p.E545K"), ("PIK3CA", "p.H1047R"), ("TP53", "p.R175H"), ("TP53", "p.R248Q"), ("TP53", "p.R273H"), ("IDH1", "p.R132H")}
TUMOR_TYPES = {"TCGA-SKCM": ("Cutaneous melanoma", "DOID:8923"), "TCGA-LUAD": ("Lung adenocarcinoma", "DOID:3910"), "TCGA-COAD": ("Colon adenocarcinoma", "DOID:234"),
               "TCGA-BRCA": ("Breast carcinoma", "DOID:3459"), "TCGA-LGG": ("Brain lower grade glioma", "DOID:3070"), "TCGA-STAD": ("Stomach adenocarcinoma", "DOID:3717")}


def say(msg: str) -> None:
    print(msg, flush=True)


def curl(url: str, dest: Path) -> None:
    """Download to <name>.part (resumable) and rename when complete, so an interrupted download is never mistaken for a finished one."""
    if dest.exists() and dest.stat().st_size > 0:
        say(f"  have {dest.name}")
        return
    part = dest.with_name(dest.name + ".part")
    say(f"  downloading {url}")
    if shutil.which("curl"):
        subprocess.run(["curl", "-fSL", "--retry", "3", "-C", "-", "-o", str(part), url], check=True)
    else:
        urllib.request.urlretrieve(url, part)  # noqa: S310
    part.rename(dest)


def gunzip(src: Path, dest: Path) -> None:
    """Write a plain-text copy (the built-in FASTA reader needs it); accepts .gz or an already plain file. Written as .part, then renamed."""
    if dest.exists() and dest.stat().st_size > 0:
        return
    say(f"  preparing {dest.name} from {src.name} (a few minutes for the genome)")
    part = dest.with_name(dest.name + ".part")
    with (gzip.open(src, "rb") if src.suffix == ".gz" else open(src, "rb")) as i, open(part, "wb") as o:
        shutil.copyfileobj(i, o, 1 << 20)
    part.rename(dest)


def opener(p: Path):  # noqa: ANN201
    return gzip.open(p, "rt") if p.suffix == ".gz" else open(p)


# --------------------------------------------------------------------------- Ensembl REST (light mode: no multi-GB annotation downloads)
REST = "https://rest.ensembl.org"
SEVERITY = ["pathogenic", "likely_pathogenic", "conflicting_classifications_of_pathogenicity", "uncertain_significance", "likely_benign", "benign"]


def rest_json(path: str, body: dict | None = None, retries: int = 4) -> object:
    import time
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    for attempt in range(retries):
        req = urllib.request.Request(REST + path, data=json.dumps(body).encode() if body is not None else None, headers=headers)  # noqa: S310
        try:
            with urllib.request.urlopen(req, timeout=120) as r:  # noqa: S310
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < retries - 1:
                time.sleep(float(e.headers.get("Retry-After", "2")))
                continue
            raise
        except urllib.error.URLError:
            if attempt == retries - 1:
                raise
            time.sleep(2 * (attempt + 1))
    raise RuntimeError("unreachable")


def gff3_from_lookup(genes: dict) -> list[str]:
    """GFF3 (canonical protein-coding transcript per gene) from Ensembl REST lookup/symbol?expand=1 JSON. CDS = exons clipped to the translation's genomic range."""
    out = ["##gff-version 3", "# generated by scripts/real_case.py from Ensembl REST (canonical transcripts of the panel genes)"]
    for sym in sorted(genes):
        g = genes[sym]
        if not g or g.get("biotype") != "protein_coding":
            continue
        txs = [t for t in g.get("Transcript", []) if t.get("biotype") == "protein_coding" and t.get("Translation")]
        if not txs:
            continue
        tx = next((t for t in txs if t.get("is_canonical")), None) or max(txs, key=lambda t: t["Translation"].get("length", 0))
        strand = "+" if g["strand"] == 1 else "-"
        c = g["seq_region_name"]
        gid, tid = g["id"], tx["id"]
        out.append(f"{c}\tensembl\tgene\t{g['start']}\t{g['end']}\t.\t{strand}\t.\tID=gene:{gid};Name={sym};biotype=protein_coding")
        out.append(f"{c}\tensembl\tmRNA\t{tx['start']}\t{tx['end']}\t.\t{strand}\t.\tID=transcript:{tid};Parent=gene:{gid};Name={tx.get('display_name', tid)};biotype=protein_coding;tag=Ensembl_canonical")
        exons = sorted(tx["Exon"], key=lambda e: e["start"])
        out += [f"{c}\tensembl\texon\t{e['start']}\t{e['end']}\t.\t{strand}\t.\tParent=transcript:{tid}" for e in exons]
        ts, te = tx["Translation"]["start"], tx["Translation"]["end"]
        segs = [(max(e["start"], ts), min(e["end"], te)) for e in exons if e["end"] >= ts and e["start"] <= te]
        done = 0
        for a, b in (segs if strand == "+" else segs[::-1]):  # transcript order decides the phase
            out.append(f"{c}\tensembl\tCDS\t{a}\t{b}\t.\t{strand}\t{(3 - done % 3) % 3}\tParent=transcript:{tid}")
            done += b - a + 1
    return out


def light_gene_model(dest: Path, symbols: list[str]) -> None:
    say(f"  Ensembl REST: gene models of {len(symbols)} panel genes")
    data = rest_json("/lookup/symbol/homo_sapiens?expand=1", {"symbols": symbols})
    lines = gff3_from_lookup(data)  # type: ignore[arg-type]
    dest.write_text("\n".join(lines) + "\n")
    say(f"  {sum(1 for ln in lines if ln.split(chr(9))[2:3] == ['gene'])} genes written")


def clinvar_via_vep(case_vcf: Path, dest: Path, build: str) -> int:
    """ClinVar significance for the SNVs of this case via Ensembl VEP REST (colocated variants). No review status is available this way. Indels are not looked up."""
    recs = []
    for ln in case_vcf.read_text().splitlines():
        if ln.startswith("#"):
            continue
        f = ln.split("\t")
        if len(f[3]) == 1 and len(f[4]) == 1:
            recs.append((f[0], int(f[1]), f[3], f[4]))
    found: dict[tuple, str] = {}
    for i in range(0, len(recs), 100):
        batch = recs[i:i + 100]
        try:
            res = rest_json("/vep/homo_sapiens/region", {"variants": [f"{c} {p} . {r} {a} . . ." for c, p, r, a in batch]})
        except Exception as e:  # noqa: BLE001
            say(f"  warning: VEP lookup failed ({e}); continuing without ClinVar for this batch")
            continue
        for entry in res:  # type: ignore[union-attr]
            parts = str(entry.get("input", "")).split()
            if len(parts) < 5:
                continue
            key, alt = (parts[0], int(parts[1]), parts[3], parts[4]), parts[4]
            best = None
            for cv in entry.get("colocated_variants") or []:
                sigs = []
                if cv.get("clin_sig_allele"):
                    sigs = [pair.partition(":")[2] for pair in cv["clin_sig_allele"].split(";") if pair.partition(":")[0] == alt]
                elif cv.get("clin_sig") and alt in str(cv.get("allele_string", "")).split("/")[1:]:
                    sigs = list(cv["clin_sig"])
                for sg in sigs:
                    sg = sg.strip().lower().replace(" ", "_")
                    if sg in SEVERITY and (best is None or SEVERITY.index(sg) < SEVERITY.index(best)):
                        best = sg
            if best:
                found[key] = best[0].upper() + best[1:]
    hdr = ["##fileformat=VCFv4.2", "##source=ClinVar clinical significance as reported by Ensembl VEP REST (colocated variants); review status not available", f"##reference={build}",
           '##INFO=<ID=CLNSIG,Number=.,Type=String,Description="Clinical significance">', '##INFO=<ID=CLNREVSTAT,Number=.,Type=String,Description="Review status">', "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO"]
    rows = [f"{c}\t{p}\t.\t{r}\t{a}\t.\t.\tCLNSIG={sig};CLNREVSTAT=no_assertion_provided" for (c, p, r, a), sig in sorted(found.items())]
    dest.write_text("\n".join(hdr + rows) + "\n")
    return len(rows)


# --------------------------------------------------------------------------- fetch
def gdc_candidates(project: str, n: int) -> list[dict]:
    flt = {"op": "and", "content": [{"op": "in", "content": {"field": "cases.project.project_id", "value": [project]}},
                                    {"op": "in", "content": {"field": "data_type", "value": ["Masked Somatic Mutation"]}},
                                    {"op": "in", "content": {"field": "access", "value": ["open"]}}]}
    q = urllib.parse.urlencode({"filters": json.dumps(flt), "fields": "file_id,file_name,file_size,cases.submitter_id", "size": str(n), "format": "JSON"})
    with urllib.request.urlopen(f"{GDC}/files?{q}", timeout=60) as r:  # noqa: S310
        return json.load(r)["data"]["hits"]


def download_with_retries(url: str, dest: Path, tries: int = 4) -> bool:
    import time
    part = dest.with_name(dest.name + ".part")
    for i in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=120) as r, open(part, "wb") as o:  # noqa: S310
                shutil.copyfileobj(r, o)
            part.rename(dest)
            return True
        except (OSError, urllib.error.URLError) as e:
            say(f"    attempt {i + 1}/{tries} failed: {e}")
            time.sleep(3 * (i + 1))
    part.unlink(missing_ok=True)
    return False


def cmd_fetch(a: argparse.Namespace) -> None:
    d = Path(a.dir)
    (d / "maf").mkdir(parents=True, exist_ok=True)
    say("1/3 reference genome")
    if (d / "genome.fa").exists():
        say("  have genome.fa")
    elif a.fasta:
        gunzip(Path(a.fasta), d / "genome.fa")
    else:
        curl(URLS["fasta"], d / "genome.fa.gz")
        gunzip(d / "genome.fa.gz", d / "genome.fa")
    say("2/3 gene model and ClinVar")
    if a.light:
        light_gene_model(d / "genes.gff3", PANEL)
        say("  ClinVar: looked up through Ensembl VEP for the case variants in the next step")
    else:
        curl(URLS["gff3"], d / "genes.gff3.gz")
        curl(URLS["clinvar"], d / "clinvar.vcf.gz")
    (d / "RETRIEVED.txt").write_text(f"Ensembl GRCh38; gene model {'REST (canonical transcripts)' if a.light else 'release ' + ENSEMBL}; retrieved {datetime.now(UTC).date()}\n")
    say(f"3/3 open-access TCGA MAF files from the GDC ({a.project}, up to {a.candidates})")
    got = 0
    for h in gdc_candidates(a.project, a.candidates):
        dest = d / "maf" / f"{a.project}__{h['file_id']}.maf.gz"
        if dest.exists() or download_with_retries(f"{GDC}/data/{h['file_id']}", dest):
            got += 1
            say(f"  {dest.name}  ({h['file_size'] // 1024} KB)")
        else:
            say(f"  skipped {h['file_id']} (download failed after retries)")
    if not got:
        sys.exit("no MAF file could be downloaded; check the connection and run fetch again")
    say("done. next: python scripts/real_case.py prepare")


# --------------------------------------------------------------------------- prepare
def attrs(col9: str) -> dict[str, str]:
    return dict(kv.split("=", 1) for kv in col9.strip().split(";") if "=" in kv)


def subset_gff3(src: Path, dest: Path, genes: set[str]) -> dict:
    """Keep the panel genes and every descendant feature; return per-contig gene intervals and the merged coding territory."""
    kept: set[str] = set()
    intervals: dict[str, list[tuple[int, int, str]]] = {}
    cds: dict[str, list[tuple[int, int]]] = {}
    n_genes = 0
    with opener(src) as i, open(dest, "w") as o:
        o.write("##gff-version 3\n")
        for line in i:
            if line.startswith("#"):
                continue
            f = line.rstrip("\n").split("\t")
            if len(f) < 9:
                continue
            at = attrs(f[8])
            if f[2] in {"gene", "ncRNA_gene", "pseudogene"}:
                if at.get("Name") in genes and at.get("biotype", "protein_coding") == "protein_coding":
                    kept.add(at.get("ID", ""))
                    intervals.setdefault(f[0], []).append((int(f[3]), int(f[4]), at["Name"]))
                    n_genes += 1
                    o.write(line)
                continue
            if at.get("Parent") in kept:
                if at.get("ID"):
                    kept.add(at["ID"])
                o.write(line)
                if f[2] == "CDS":
                    cds.setdefault(f[0], []).append((int(f[3]), int(f[4])))
    territory = 0
    for segs in cds.values():
        end = -1
        for s, e in sorted(segs):
            s = max(s, end + 1)
            if e >= s:
                territory += e - s + 1
                end = e
    found = {g for ivs in intervals.values() for _, _, g in ivs}
    return {"intervals": intervals, "territory_bases": territory, "genes_found": sorted(found), "genes_missing": sorted(genes - found), "n_genes": n_genes}


def in_panel(intervals: dict, contig: str, pos: int) -> str | None:
    for s, e, g in intervals.get(contig, []):
        if s <= pos <= e:
            return g
    return None


def subset_clinvar(src: Path, dest: Path, intervals: dict) -> int:
    n = 0
    with opener(src) as i, open(dest, "w") as o:
        for line in i:
            if line.startswith("#"):
                o.write(line)
                continue
            f = line.split("\t", 3)
            if in_panel(intervals, f[0], int(f[1])):
                o.write(line)
                n += 1
    return n


def read_maf(p: Path) -> list[dict]:
    rows, head = [], None
    with opener(p) as fh:
        for line in fh:
            if line.startswith("#") or not line.strip():
                continue
            f = line.rstrip("\n").split("\t")
            if head is None:
                head = f
                continue
            rows.append(dict(zip(head, f, strict=False)))
    return rows


def ival(x: str | None) -> int | None:
    return int(x) if x not in (None, "", "NA", ".") and re.fullmatch(r"\d+", x) else None


def maf_to_vcf(maf: Path, dest: Path, ref, intervals: dict, build: str) -> dict:  # noqa: ANN001
    """GDC masked MAF -> VCF with tumor + normal columns (AD/DP from the MAF read counts). Indels get their anchor base from the reference FASTA."""
    rows = read_maf(maf)
    tumor = next((r["Tumor_Sample_Barcode"] for r in rows if r.get("Tumor_Sample_Barcode")), "TUMOR")
    normal = next((r["Matched_Norm_Sample_Barcode"] for r in rows if r.get("Matched_Norm_Sample_Barcode")), "NORMAL")
    out, stats = [], {"maf_rows": len(rows), "in_panel": 0, "written": 0, "skipped_ref_mismatch": 0, "skipped_other": 0, "normal_evaluable": 0}
    for r in rows:
        contig, _ = ref.resolve_contig(r["Chromosome"])
        if contig is None:
            stats["skipped_other"] += 1
            continue
        s, e = int(r["Start_Position"]), int(r["End_Position"])
        if not in_panel(intervals, contig, s):
            continue
        stats["in_panel"] += 1
        vt, rf, alt = r["Variant_Type"], r["Reference_Allele"], r["Tumor_Seq_Allele2"]
        try:
            if vt in ("SNP", "DNP", "TNP", "ONP"):
                pos = s
                if ref.fetch(contig, s - 1, s - 1 + len(rf)).upper() != rf.upper():
                    stats["skipped_ref_mismatch"] += 1
                    continue
            elif vt == "DEL":
                pos = s - 1
                anchor = ref.fetch(contig, pos - 1, pos).upper()
                if ref.fetch(contig, s - 1, e).upper() != rf.upper():
                    stats["skipped_ref_mismatch"] += 1
                    continue
                rf, alt = anchor + rf, anchor
            elif vt == "INS":
                pos = s
                anchor = ref.fetch(contig, pos - 1, pos).upper()
                rf, alt = anchor, anchor + alt
            else:
                stats["skipped_other"] += 1
                continue
        except Exception:  # noqa: BLE001
            stats["skipped_other"] += 1
            continue
        td, tr, ta = ival(r.get("t_depth")), ival(r.get("t_ref_count")), ival(r.get("t_alt_count"))
        nd, nr, na = ival(r.get("n_depth")), ival(r.get("n_ref_count")), ival(r.get("n_alt_count"))
        tdp = td if td is not None else (tr + ta if tr is not None and ta is not None else None)
        ndp = nd if nd is not None else (nr + na if nr is not None and na is not None else None)
        tcol = f"0/1:{tr},{ta}:{tdp}" if tr is not None and ta is not None and tdp is not None else "./."
        ncol = (f"{'0/1' if (na or 0) > 0 else '0/0'}:{nr},{na}:{ndp}" if nr is not None and na is not None and ndp is not None else "./.")
        stats["normal_evaluable"] += bool(ndp is not None and ndp >= 8 and na is not None)  # the pipeline needs normal depth >= normal_min_depth (8) to judge a variant germline
        flt = re.sub(r"[^A-Za-z0-9_.]+", "_", r.get("FILTER") or "PASS") or "PASS"
        out.append((list(ref.contigs).index(contig), pos, f"{contig}\t{pos}\t.\t{rf.upper()}\t{alt.upper()}\t.\t{flt}\t.\tGT:AD:DP\t{tcol}\t{ncol}"))
        stats["written"] += 1
    used = sorted({o[0] for o in out})
    names = list(ref.contigs)
    flt_ids = sorted({o[2].split("\t")[6] for o in out} - {"PASS"})
    hdr = ["##fileformat=VCFv4.2", f"##source=converted from GDC masked somatic mutation MAF {maf.name} (TCGA open access) by OncoInterpret scripts/real_case.py", f"##reference={build}"]
    hdr += [f"##contig=<ID={names[i]},length={ref.length(names[i])},assembly={build}>" for i in used]
    hdr += ['##FILTER=<ID=PASS,Description="All filters passed">', *[f'##FILTER=<ID={x},Description="Caller filter carried over from the MAF">' for x in flt_ids],
            '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">', '##FORMAT=<ID=AD,Number=R,Type=Integer,Description="Allelic depths">',
            '##FORMAT=<ID=DP,Number=1,Type=Integer,Description="Read depth">', f"#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\t{tumor}\t{normal}"]
    dest.write_text("\n".join(hdr + [o[2] for o in sorted(out, key=lambda t: (t[0], t[1]))]) + "\n")
    return {"tumor": tumor, "normal": normal, **stats}


def maf_score(rows: list[dict], intervals: dict) -> tuple[int, int]:
    n = hs = 0
    for r in rows:
        if in_panel(intervals, r["Chromosome"].removeprefix("chr"), int(r["Start_Position"])) or in_panel(intervals, r["Chromosome"], int(r["Start_Position"])):
            n += 1
            hs += (r.get("Hugo_Symbol"), r.get("HGVSp_Short")) in HOTSPOTS
    return hs, n


def cmd_prepare(a: argparse.Namespace) -> None:
    from pipeline.adapters.reference import FastaReference
    d = Path(a.dir)
    say("1/4 panel gene model")
    g = subset_gff3(d / "genes.gff3.gz" if (d / "genes.gff3.gz").exists() else d / "genes.gff3", d / "panel_genes.gff3", set(PANEL))
    say(f"  {g['n_genes']} genes, coding territory {g['territory_bases']:,} bases; missing from the GFF3: {g['genes_missing'] or 'none'}")
    cv = d / "clinvar.vcf.gz" if (d / "clinvar.vcf.gz").exists() else d / "clinvar.vcf"
    if cv.exists():
        say("2/4 ClinVar restricted to the panel genes")
        n = subset_clinvar(cv, d / "clinvar_panel.vcf", g["intervals"])
        say(f"  {n:,} ClinVar records in panel genes")
    else:
        say("2/4 ClinVar: will be looked up through Ensembl VEP for this case (light mode)")
        n = 0
    say("3/4 choosing the TCGA case")
    ref = FastaReference(d / "genome.fa", a.build)
    best = None
    for p in sorted((d / "maf").glob("*.maf.gz")) + sorted((d / "maf").glob("*.maf")):
        rows = read_maf(p)
        hs, n_panel = maf_score(rows, g["intervals"])
        score = hs * 100 + min(n_panel, 40) - (50 if n_panel > 150 else 0)
        say(f"  {p.name}: {n_panel} panel variants, {hs} well-known hotspot(s), score {score}")
        if n_panel >= 5 and (best is None or score > best[0]):
            best = (score, p)
    if best is None:
        sys.exit("no MAF with at least 5 panel variants; fetch more candidates (--candidates 60) or another --project")
    say(f"4/4 converting {best[1].name} to VCF")
    stats = maf_to_vcf(best[1], d / "case.vcf", ref, g["intervals"], a.build)
    say("  " + json.dumps(stats))
    clinvar_src = "ClinVar GRCh38 VCF"
    if not cv.exists():
        n = clinvar_via_vep(d / "case.vcf", d / "clinvar_panel.vcf", a.build)
        clinvar_src = "ClinVar significance via Ensembl VEP REST (no review status; SNVs only)"
        say(f"  {n} variants with a ClinVar classification")
    project = best[1].name.split("__")[0]
    meta = {"vcf": "case.vcf", "maf": best[1].name, "project": project, "build": a.build, "territory_bases": g["territory_bases"], **stats, "clinvar_records": n, "clinvar_source": clinvar_src,
            "retrieved": (d / "RETRIEVED.txt").read_text().strip() if (d / "RETRIEVED.txt").exists() else "", "clinvar_file_date": (datetime.fromtimestamp(cv.stat().st_mtime, UTC) if cv.exists() else datetime.now(UTC)).date().isoformat()}
    (d / "case.json").write_text(json.dumps(meta, indent=1))
    say("done. next: python scripts/real_case.py run")


# --------------------------------------------------------------------------- run
def build_config(d: Path, meta: dict, out: Path) -> dict:
    from pipeline.workflows.config import load_profile
    tumor_type, doid = TUMOR_TYPES.get(meta["project"], (meta["project"], None))
    sample = {"sample_code": meta["tumor"], "sample_type": "TUMOR", "assay_type": "WES-derived panel (TCGA exome restricted to cancer genes)", "panel_name": f"onco-{len(PANEL)}-gene-panel", "callable_bases": meta["territory_bases"],
              "tumor_type": tumor_type, "disease_ontology_id": doid, "reference_build": meta["build"], "vcf_sample_name": meta["tumor"], "normal_sample": meta["normal"]}
    retrieved = f"{meta['clinvar_file_date']}T00:00:00+00:00"
    profile = load_profile("default-somatic-v1")
    if not meta.get("normal_evaluable"):
        # The MAF carries no usable matched-normal read counts. TCGA's masked somatic MAF has already had germline calls removed, so TMB is computed without a
        # further germline filter and that choice is recorded in the report (germline handling: none_acknowledged).
        profile["tmb_policy"] = {**profile["tmb_policy"], "germline_handling": "none_acknowledged"}
    return {"run_id": "real-case", "vcf_path": str(d / meta["vcf"]), "out_dir": str(out), "sample": sample, "profile": profile,
            "reference": {"fasta": str(d / "genome.fa"), "build": meta["build"]}, "annotation": {"engine": "genemodel", "gff3": str(d / "panel_genes.gff3")},
            "evidence": {"clinvar": {"path": str(d / "clinvar_panel.vcf"), "assembly": meta["build"], "release_version": f"clinvar-{meta['clinvar_file_date']}", "retrieved_at": retrieved, "coverage": "subset"}}}


def cmd_run(a: argparse.Namespace) -> None:
    from pipeline.stages.report import write_reports
    from pipeline.workflows.runner import run_pipeline
    d, out = Path(a.dir), Path(a.out)
    meta = json.loads((d / "case.json").read_text())
    res = run_pipeline(build_config(d, meta, out), resume=False)
    say(f"status: {res['status']}  {res.get('error') or ''}")
    if res["status"] != "COMPLETED":
        sys.exit(1)
    write_reports(res, out)
    s = res["summary"]
    say(f"variants: {s['n_variants']}  by level: {s['by_candidate_level']}")
    for b in res["biomarkers"]:
        say(f"  {b['biomarker_type']}: {b['status']} {b.get('value') if b.get('value') is not None else ''} {b.get('unit') or ''}")
    say("top candidates:")
    for v in [v for v in res["variants"] if v["candidate_level"] in ("CANDIDATE_HIGH", "CANDIDATE")][:15]:
        say(f"  {v['gene_symbol']:8} {v['hgvs_p'] or v['hgvs_c'] or v['key']:28} {v['candidate_level']:15} VAF {v['vaf'] if v['vaf'] is None else round(v['vaf'], 2)}  ClinVar: {v['clinvar'] or '-'}")
    if not meta.get("normal_evaluable"):
        say("note: the MAF has no usable matched-normal read counts, so TMB was computed without a germline filter (TCGA's masked MAF is already germline-filtered).")
    say(f"reports written to {out}/ (report.html, report.pdf, variants.csv, report.json)")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("fetch", cmd_fetch), ("prepare", cmd_prepare), ("run", cmd_run)):
        p = sub.add_parser(name)
        p.add_argument("--dir", default="datasets/real")
        p.add_argument("--build", default="GRCh38", help=argparse.SUPPRESS)
        if name == "fetch":
            p.add_argument("--project", default="TCGA-SKCM")
            p.add_argument("--candidates", type=int, default=25)
            p.add_argument("--fasta", help="an already downloaded Homo_sapiens.GRCh38.dna.primary_assembly.fa(.gz)")
            p.add_argument("--light", action="store_true", help="gene model and ClinVar through the Ensembl REST service (a few MB) instead of multi-GB downloads")
        if name == "run":
            p.add_argument("--out", default="real_case_output")
        p.set_defaults(fn=fn)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
