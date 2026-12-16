"""scripts/real_case.py on look-alike fixtures (Ensembl-style GFF3, GDC-style MAF with '-' indel alleles). The live downloads are NOT exercised here."""
import argparse
import gzip
import importlib.util
import json
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DP = ROOT / "datasets" / "demo_panel"
ASM = "ONCO-DEMO-PANEL-1"
EXP = json.loads((DP / "expected.json").read_text())
spec = importlib.util.spec_from_file_location("real_case", ROOT / "scripts" / "real_case.py")
rc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rc)

MAF_COLS = ["Hugo_Symbol", "Chromosome", "Start_Position", "End_Position", "Variant_Type", "Reference_Allele", "Tumor_Seq_Allele2", "HGVSp_Short", "t_depth", "t_ref_count", "t_alt_count",
            "n_depth", "n_ref_count", "n_alt_count", "FILTER", "Tumor_Sample_Barcode", "Matched_Norm_Sample_Barcode"]


def maf_row(gene, contig, s, e, vt, ref, alt, hp, t=(300, 190, 110), n=(280, 280, 0), flt="PASS"):
    return [gene, contig, s, e, vt, ref, alt, hp, t[0], t[1], t[2], n[0], n[1], n[2], flt, "TCGA-AA-0001-01A-11D-0001-01", "TCGA-AA-0001-10A-01D-0001-01"]


def build_fixture(ensembl_names: bool = False) -> Path:
    """ensembl_names=True renames contigs 'chr7' -> '7' in the reference, gene model and ClinVar (as Ensembl/NCBI files do) while the MAF keeps GDC's 'chr7'."""
    d = Path(tempfile.mkdtemp())
    (d / "maf").mkdir()
    for src, name in ((DP / "reference" / "onco_demo_panel_1.fa", "genome.fa"), (DP / "annotation" / "onco_demo_panel_genes.gff3", "genes.gff3"), (DP / "evidence" / "clinvar_demo_panel.vcf", "clinvar.vcf")):
        txt = src.read_text()
        if ensembl_names:
            txt = "\n".join(re.sub(r"^(>|)chr", r"\1", ln) if not ln.startswith("##") else ln.replace("ID=chr", "ID=") for ln in txt.splitlines()) + "\n"
        (d / name).write_text(txt)
    V = EXP["variants"]
    rows = [maf_row("BRAF", "chr7", V["braf_v600e"]["pos"], V["braf_v600e"]["pos"], "SNP", V["braf_v600e"]["ref"], V["braf_v600e"]["alt"], "p.V600E", (412, 250, 162)),
            maf_row("KRAS", "chr12", V["kras_g12d"]["pos"], V["kras_g12d"]["pos"], "SNP", V["kras_g12d"]["ref"], V["kras_g12d"]["alt"], "p.G12D"),
            maf_row("TP53", "chr17", V["tp53_r273h"]["pos"], V["tp53_r273h"]["pos"], "SNP", V["tp53_r273h"]["ref"], V["tp53_r273h"]["alt"], "p.R273H"),
            maf_row("PTEN", "chr10", V["pten_fs"]["key_pos"] + 1, V["pten_fs"]["key_pos"] + 1, "DEL", V["pten_fs"]["key_ref"][1:], "-", "p.K267fs"),
            maf_row("PTEN", "chr10", V["pten_r130x"]["pos"] + 30, V["pten_r130x"]["pos"] + 31, "INS", "-", "T", "p.X"),
            maf_row("EGFR", "chr7", V["egfr_l858r"]["pos"], V["egfr_l858r"]["pos"], "SNP", "A" if V["egfr_l858r"]["ref"] != "A" else "C", V["egfr_l858r"]["alt"], "p.L858R"),  # REF mismatch: skipped
            maf_row("OFFPANEL", "chr1", 5, 5, "SNP", "A", "C", "p.X")]  # outside every panel gene: ignored
    with gzip.open(d / "maf" / "TCGA-SKCM__fixture.maf.gz", "wt") as fh:
        fh.write("#version gdc-1.0.0\n" + "\t".join(MAF_COLS) + "\n" + "\n".join("\t".join(map(str, r)) for r in rows) + "\n")
    return d


class RealCaseNoNormalCounts(unittest.TestCase):
    def test_tmb_without_normal_read_counts_is_explicit_about_germline_handling(self):
        d = build_fixture()
        maf = d / "maf" / "TCGA-SKCM__fixture.maf.gz"
        txt = gzip.open(maf, "rt").read().splitlines()
        head = txt[1].split("\t")
        cols = [head.index(c) for c in ("n_depth", "n_ref_count", "n_alt_count")]
        out = txt[:2]
        for ln in txt[2:]:
            f = ln.split("\t")
            for c in cols:
                f[c] = ""
            out.append("\t".join(f))
        with gzip.open(maf, "wt") as fh:
            fh.write("\n".join(out) + "\n")
        rc.cmd_prepare(argparse.Namespace(dir=str(d), build=ASM))
        meta = json.loads((d / "case.json").read_text())
        self.assertEqual(meta["normal_evaluable"], 0)
        from pipeline.workflows.runner import run_pipeline
        res = run_pipeline(rc.build_config(d, meta, Path(tempfile.mkdtemp())), resume=False)
        tmb = next(b for b in res["biomarkers"] if b["biomarker_type"] == "TMB")
        self.assertEqual(tmb["status"], "AVAILABLE")
        self.assertIn("none_acknowledged", json.dumps(tmb))


class RealCaseRest(unittest.TestCase):
    """Light mode against a fake Ensembl REST service built from the demo panel."""

    def fake_lookup(self):
        gff = [ln.split("\t") for ln in (DP / "annotation" / "onco_demo_panel_genes.gff3").read_text().splitlines() if ln and not ln.startswith("#")]
        genes = {}
        for f in gff:
            at = rc.attrs(f[8])
            if f[2] == "gene":
                genes[at["Name"]] = {"id": at["ID"][5:], "biotype": "protein_coding", "seq_region_name": f[0].removeprefix("chr"), "start": int(f[3]), "end": int(f[4]), "strand": 1 if f[6] == "+" else -1, "Transcript": []}
        by_tx = {}
        for f in gff:
            at = rc.attrs(f[8])
            if f[2] == "mRNA":
                name = next(n for n, g in genes.items() if g["id"] == at["Parent"][5:])
                tx = {"id": at["ID"][11:], "biotype": "protein_coding", "is_canonical": 1, "start": int(f[3]), "end": int(f[4]), "display_name": at["Name"], "Exon": [], "Translation": {"length": 0, "start": 10**12, "end": 0}}
                genes[name]["Transcript"].append(tx)
                by_tx[at["ID"]] = tx
        for f in gff:
            at = rc.attrs(f[8])
            if f[2] == "exon":
                by_tx[at["Parent"]]["Exon"].append({"start": int(f[3]), "end": int(f[4])})
            if f[2] == "CDS":
                t = by_tx[at["Parent"]]["Translation"]
                t["start"], t["end"] = min(t["start"], int(f[3])), max(t["end"], int(f[4]))
                t["length"] += (int(f[4]) - int(f[3]) + 1) // 3
        return genes

    def test_gene_model_from_rest_matches_the_source_cds(self):
        lines = rc.gff3_from_lookup(self.fake_lookup())
        got = {(ln.split("\t")[0], ln.split("\t")[3], ln.split("\t")[4]) for ln in lines if ln.split("\t")[2:3] == ["CDS"]}
        want = {(ln.split("\t")[0].removeprefix("chr"), ln.split("\t")[3], ln.split("\t")[4]) for ln in (DP / "annotation" / "onco_demo_panel_genes.gff3").read_text().splitlines()
                if ln and not ln.startswith("#") and ln.split("\t")[2] == "CDS"}
        self.assertEqual(got, want)
        self.assertTrue(all("tag=Ensembl_canonical" in ln for ln in lines if ln.split("\t")[2:3] == ["mRNA"]))

    def test_clinvar_from_vep(self):
        d = Path(tempfile.mkdtemp())
        (d / "case.vcf").write_text("##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n7\t140753336\t.\tA\tT\t.\tPASS\t.\n7\t100\t.\tC\tG\t.\tPASS\t.\n7\t200\t.\tCA\tC\t.\tPASS\t.\n")
        calls = []

        def fake(path, body=None, retries=4):
            calls.append(body)
            return [{"input": "7 140753336 . A T . . .", "colocated_variants": [{"clin_sig_allele": "T:likely_pathogenic;T:pathogenic", "allele_string": "A/T"}]},
                    {"input": "7 100 . C G . . .", "colocated_variants": [{"id": "rs1", "allele_string": "C/G"}]}]
        original = rc.rest_json
        rc.rest_json = fake
        try:
            n = rc.clinvar_via_vep(d / "case.vcf", d / "clinvar.vcf", ASM)
        finally:
            rc.rest_json = original
        self.assertEqual(n, 1)
        self.assertEqual(len(calls[0]["variants"]), 2)  # the indel is not sent
        self.assertIn("CLNSIG=Pathogenic", (d / "clinvar.vcf").read_text())


class RealCaseEnsemblNames(unittest.TestCase):
    def test_gdc_chr_prefixed_maf_on_an_unprefixed_reference(self):
        d = build_fixture(ensembl_names=True)
        rc.cmd_prepare(argparse.Namespace(dir=str(d), build=ASM))
        meta = json.loads((d / "case.json").read_text())
        self.assertEqual((meta["in_panel"], meta["written"]), (6, 5))
        vcf = (d / "case.vcf").read_text()
        self.assertIn("##contig=<ID=7,", vcf)
        self.assertNotIn("\nchr", vcf)
        res = __import__("pipeline.workflows.runner", fromlist=["run_pipeline"]).run_pipeline(rc.build_config(d, meta, Path(tempfile.mkdtemp())), resume=False)
        self.assertEqual(res["status"], "COMPLETED", res.get("error"))
        self.assertTrue(any(v["gene_symbol"] == "BRAF" and v["hgvs_p"] == "p.Val600Glu" for v in res["variants"]))


class RealCaseScript(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = build_fixture()
        rc.cmd_prepare(argparse.Namespace(dir=str(cls.d), build=ASM))
        cls.meta = json.loads((cls.d / "case.json").read_text())

    def test_panel_subset_and_territory(self):
        names = {rc.attrs(ln.split("\t")[8]).get("Name") for ln in (self.d / "panel_genes.gff3").read_text().splitlines() if ln and not ln.startswith("#") and ln.split("\t")[2] == "gene"}
        self.assertEqual(names, {"TP53", "KRAS", "NRAS", "BRAF", "EGFR", "PIK3CA", "PTEN", "IDH1"})
        self.assertEqual(self.meta["territory_bases"], sum(len(c) for c in EXP["cds"].values()))  # merged coding bases of the panel genes

    def test_maf_conversion_counts_and_representations(self):
        m = self.meta
        self.assertEqual((m["maf_rows"], m["in_panel"], m["written"], m["skipped_ref_mismatch"]), (7, 6, 5, 1))
        rows = [ln.split("\t") for ln in (self.d / "case.vcf").read_text().splitlines() if not ln.startswith("#")]
        by_pos = {(r[0], int(r[1])): r for r in rows}
        V = EXP["variants"]
        braf = by_pos[("chr7", V["braf_v600e"]["pos"])]
        self.assertEqual((braf[3], braf[4], braf[6], braf[9], braf[10]), (V["braf_v600e"]["ref"], V["braf_v600e"]["alt"], "PASS", "0/1:250,162:412", "0/0:280,0:280"))
        dele = by_pos[("chr10", V["pten_fs"]["key_pos"])]  # MAF deletion '-' converted to an anchored VCF deletion
        self.assertEqual((dele[3], dele[4]), (V["pten_fs"]["key_ref"], V["pten_fs"]["key_alt"]))
        ins = next(r for r in rows if r[0] == "chr10" and len(r[4]) == 2)  # MAF insertion converted to anchor + inserted base
        self.assertEqual(len(ins[3]), 1)
        self.assertTrue(ins[4].endswith("T"))

    def test_full_run_on_the_converted_case(self):
        out = Path(tempfile.mkdtemp())
        cfg = rc.build_config(self.d, self.meta, out)
        cfg["run_id"] = "real-case-test"
        from pipeline.stages.report import write_reports
        from pipeline.workflows.runner import run_pipeline
        res = run_pipeline(cfg, resume=False)
        self.assertEqual(res["status"], "COMPLETED", res.get("error"))
        by = {(v["gene_symbol"], v["hgvs_p"]): v for v in res["variants"]}
        braf = by[("BRAF", "p.Val600Glu")]
        self.assertEqual((braf["candidate_level"], braf["clinvar"]), ("CANDIDATE", "Pathogenic"))  # ClinVar alone: no therapeutic evidence source configured
        tmb = next(b for b in res["biomarkers"] if b["biomarker_type"] == "TMB")
        self.assertEqual(tmb["status"], "AVAILABLE")
        self.assertEqual(res["sample"]["callable_bases"], self.meta["territory_bases"])
        files = [f["filename"] for f in write_reports(res, out)]
        self.assertTrue({"report.pdf", "report.html", "variants.csv"} <= set(files))


if __name__ == "__main__":
    unittest.main()
