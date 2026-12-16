"""End-to-end checks for the generated demo panel (real gene symbols, generated genome). Truths come from the codon-level design in scripts/make_demo_panel.py."""
import json
import tempfile
import unittest
import uuid
from pathlib import Path

from pipeline.cli import load_profile
from pipeline.workflows.runner import run_pipeline

DP = Path(__file__).resolve().parents[2] / "datasets" / "demo_panel"
ASM = "ONCO-DEMO-PANEL-1"
EXP = json.loads((DP / "expected.json").read_text())
_CACHE: dict[str, dict] = {}


def run_sample(name: str) -> dict:
    if name not in _CACHE:
        s = EXP["samples"][name]
        meta = {"assembly": ASM, "release_version": "DEMO-PANEL-1.0", "retrieved_at": "2026-12-01T00:00:00+00:00"}
        sample = {"sample_code": s["samples"][0], "sample_type": "TUMOR", "assay_type": "TARGETED-PANEL", "panel_name": "onco-demo-panel-v1", "callable_bases": s["callable"], "tumor_type": s["tumor"],
                  "disease_ontology_id": s["doid"], "reference_build": ASM, "vcf_sample_name": s["samples"][0], "normal_sample": s["samples"][1] if len(s["samples"]) > 1 else None}
        cfg = {"run_id": str(uuid.uuid4()), "vcf_path": str(DP / "vcf" / f"{name}.vcf"), "out_dir": tempfile.mkdtemp(), "sample": sample, "profile": load_profile("default-somatic-v1"),
               "reference": {"fasta": str(DP / "reference" / "onco_demo_panel_1.fa"), "build": ASM}, "annotation": {"engine": "genemodel", "gff3": str(DP / "annotation" / "onco_demo_panel_genes.gff3")},
               "evidence": {"clinvar": {"path": str(DP / "evidence" / "clinvar_demo_panel.vcf"), "coverage": "subset", **meta}, "gnomad": {"path": str(DP / "evidence" / "gnomad_demo_panel.vcf"), "coverage": "subset", **meta},
                            "civic": {"variants": str(DP / "evidence" / "civic_variants.tsv"), "evidence": str(DP / "evidence" / "civic_evidence.tsv"), "coverage": "subset", **meta}},
               "cohort": {"study_dir": str(DP / "cohort" / "demo_panel_cohort"), "release_version": "DEMO-PANEL-1.0", "retrieved_at": meta["retrieved_at"]}}
        _CACHE[name] = run_pipeline(cfg, resume=False)
    return _CACHE[name]


def find(res: dict, gene: str, hgvs_p: str) -> dict:
    return next(v for v in res["variants"] if v["gene_symbol"] == gene and v["hgvs_p"] == hgvs_p)


class DemoPanel(unittest.TestCase):
    def test_every_sample_completes(self):
        for name in EXP["samples"]:
            res = run_sample(name)
            self.assertEqual(res["status"], "COMPLETED", name)
            self.assertEqual(res["biomarkers"][0]["status"], "AVAILABLE", name)  # TMB has a declared denominator

    def test_designed_variants_are_annotated_as_designed(self):
        checked = 0
        for name in EXP["samples"]:
            by_key = {(v["chrom"], v["pos"], v["ref"], v["alt"]): v for v in run_sample(name)["variants"]}
            for vname, e in EXP["variants"].items():
                v = by_key.get((e["contig"], e["pos"], e["ref"], e["alt"]))
                if v is None:
                    continue
                checked += 1
                self.assertEqual(v["gene_symbol"], e["gene"], vname)
                self.assertIn(e["consequence"], v["consequence"], vname)
                if e["hgvs_c"]:
                    self.assertEqual(v["hgvs_c"], e["hgvs_c"], vname)
                if e["hgvs_p"]:
                    self.assertEqual(v["hgvs_p"], e["hgvs_p"], vname)
                if e.get("hgvs_p_prefix"):
                    self.assertTrue(v["hgvs_p"].startswith(e["hgvs_p_prefix"]), vname)
        self.assertGreater(checked, 40)

    def test_lung_adenocarcinoma_pair(self):
        r = run_sample("luad_0142_tumor_normal")
        egfr = find(r, "EGFR", "p.Leu858Arg")
        self.assertEqual((egfr["candidate_level"], egfr["tier_hint"]), ("CANDIDATE_HIGH", "I-hint"))
        civic = [e for e in egfr["evidence"] if e["source"] == "CIViC"]
        self.assertTrue(civic and all(e["evidence_level"] == "A" for e in civic))
        self.assertEqual({g["therapy"] for g in r["gene_drug"] if g["therapy"]}, {"Erlotinib", "Osimertinib"})
        self.assertEqual(find(r, "TP53", "p.Arg273His")["candidate_level"], "CANDIDATE_HIGH")
        common = find(r, "TP53", "p.Pro72Arg")  # present in the matched normal and common in the population: never a candidate
        self.assertEqual((common["candidate_level"], common["clinvar"]), ("LOW_PRIORITY", "Benign"))
        self.assertEqual(sum(v["filter_status"] != "PASS" for v in r["variants"]), 3)  # weak_evidence, strand_bias, map_qual are kept and listed

    def test_relapse_has_resistance_variant(self):
        r = run_sample("luad_0142_relapse_tumor_only")
        self.assertEqual(find(r, "EGFR", "p.Thr790Met")["candidate_level"], "CANDIDATE_HIGH")
        self.assertIsNotNone(find(r, "EGFR", "p.Leu858Arg"))

    def test_colorectal_ras_resistance_evidence(self):
        v = find(run_sample("crc_0087_tumor_only"), "KRAS", "p.Gly12Asp")
        sig = {(e["evidence_level"], e.get("significance") or e.get("clinical_significance")) for e in v["evidence"] if e["source"] == "CIViC"}
        self.assertTrue(any(lvl == "A" for lvl, _ in sig))

    def test_melanoma_braf_and_high_tmb(self):
        r = run_sample("melanoma_0031_tumor_only")
        self.assertEqual(find(r, "BRAF", "p.Val600Glu")["candidate_level"], "CANDIDATE_HIGH")
        tmb = next(b for b in r["biomarkers"] if b["biomarker_type"] == "TMB")
        self.assertGreaterEqual(tmb["value"], 10)

    def test_csv_export_includes_the_variant_key(self):
        import csv
        import io

        from pipeline.stages.report import _csv
        rows = list(csv.DictReader(io.StringIO("".join(ln for ln in _csv(run_sample("crc_0087_tumor_only")["variants"], ",").splitlines(True) if not ln.startswith("#")))))
        self.assertTrue(rows and all(r["variant_key"].startswith(f"{ASM}:chr") for r in rows))

    def test_glioma_idh1(self):
        v = find(run_sample("glioma_0019_tumor_only"), "IDH1", "p.Arg132His")
        self.assertEqual(v["clinvar"], "Pathogenic")
        self.assertTrue(any(e["source"] == "CIViC" for e in v["evidence"]))


if __name__ == "__main__":
    unittest.main()


class ReportWording(unittest.TestCase):
    def test_reports_use_readable_labels_but_json_keeps_raw_values(self):
        import json as _json

        from pipeline.stages.report import write_reports
        out = Path(tempfile.mkdtemp())
        write_reports(run_sample("crc_0087_tumor_only"), out)
        html = (out / "report.html").read_text()
        for good in ("Sensitivity / response", "Pending review", "Insufficient evidence", "Therapeutic association"):
            self.assertIn(good, html)
        for raw in ("SENSITIVITYRESPONSE", "PENDING_REVIEW", "INSUFFICIENT_EVIDENCE"):
            self.assertNotIn(raw, html)
        from pipeline.stages.report import assay_label
        self.assertEqual((assay_label({}), assay_label({"assay_type": "WES"}), assay_label({"assay_type": "WES", "panel_name": "p1"})), ("Not specified", "WES", "WES / p1"))
        from pipeline.stages.report import LIMITATIONS, short_list
        self.assertEqual(short_list("a; b ;c;d;e"), "a; b; c (+2 more)")
        self.assertEqual((short_list(None), short_list("only one")), ("-", "only one"))
        self.assertTrue(any("germline variants" in x for x in LIMITATIONS))  # ClinVar is not a somatic classification
        raw_json = _json.loads((out / "report.json").read_text())
        self.assertEqual(raw_json["variants"][0]["review_status"], "PENDING_REVIEW")  # machine-readable output is unchanged
        self.assertTrue((out / "report.pdf").read_bytes().startswith(b"%PDF"))
