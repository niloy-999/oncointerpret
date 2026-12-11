import copy
import json
import os
import shutil
import stat
import tempfile
import unittest
from pathlib import Path

from pipeline.adapters.bcftools import ToolUnavailable, bcftools_normalized_keys, build_norm_command, compare_key_sets, find_bcftools
from pipeline.cli import DEMO_SAMPLES, SYN, synthetic_config
from pipeline.stages.annotate import VepAnnotator, parse_vep_vcf
from pipeline.tests.helpers import expected
from pipeline.workflows.runner import run_fingerprint, run_pipeline


def cfg_for(code, out, vcf=None, **sample_over):
    s = {k: v for k, v in DEMO_SAMPLES[code].items() if k != "vcf"}
    s.update(sample_over)
    return synthetic_config(vcf or SYN / "vcf" / DEMO_SAMPLES[code]["vcf"], s, out, run_id="test-run")


class Base(unittest.TestCase):
    def setUp(self):
        self.td = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.td, ignore_errors=True)


class EndToEnd(Base):
    def test_tumor_only_demo_outputs_match_design(self):
        r = run_pipeline(cfg_for("SAMPLE-TUMOR-001", self.td / "o"))
        self.assertEqual(r["status"], "COMPLETED")
        self.assertEqual([s["status"] for s in r["stages"]], ["SUCCEEDED"] * 8)
        by = {(v["hgvs_c"], v["gene_symbol"]): v for v in r["variants"]}
        exp = expected()["variants"]
        for name in ("g1_missense", "g1_stop", "g2_missense", "g2_frameshift_del", "g3_frameshift_ins", "g1_inframe_del"):
            e = exp[name]
            v = by[(e["hgvs_c"], e["gene"])]
            self.assertEqual(v["consequence"], e["consequence"], name)
            self.assertEqual(v["key"], f"SYNTHETIC-MINI-1:{e['contig']}:{e['key_pos']}:{e['key_ref']}:{e['key_alt']}", name)
        self.assertTrue(by[("c.182del", "SYNG2")]["normalization_changed"])
        self.assertTrue(by[("c.92dup", "SYNG3")]["normalization_changed"])
        self.assertEqual(r["summary"]["n_variants"], 20)
        self.assertEqual(r["summary"]["by_filter_status"], {"PASS": 17, "FILTERED": 3})
        reasons = {v["hgvs_p"] or v["hgvs_c"]: v["filter_reasons"] for v in r["variants"] if v["filter_status"] == "FILTERED"}
        self.assertEqual(reasons["p.Val140Ile"], ["CALLER_FILTER:LowQual"])
        self.assertEqual(reasons["p.Ser20Leu"], ["LOW_DEPTH", "LOW_ALT_DEPTH"])
        self.assertEqual(reasons["c.150+101A>G"], ["NO_CALL"])
        tmb = r["biomarkers"][0]
        self.assertEqual((tmb["status"], tmb["value"]), ("NOT_COMPUTABLE", None))
        self.assertEqual([b["status"] for b in r["biomarkers"][1:]], ["NOT_AVAILABLE", "NOT_AVAILABLE"])
        names = {s["name"]: s["status"] for s in r["sources"]}
        self.assertEqual((names["COSMIC"], names["OncoKB"]), ("LICENSE_REQUIRED", "LICENSE_REQUIRED"))
        self.assertTrue(all(s.get("synthetic") for s in r["sources"] if s["name"] in {"ClinVar", "gnomAD", "CIViC"}))

    def test_paired_sample_tmb_is_hand_checkable(self):
        r = run_pipeline(cfg_for("SAMPLE-TUMOR-002", self.td / "o"))
        tmb = r["biomarkers"][0]
        self.assertEqual(tmb["status"], "AVAILABLE")
        self.assertAlmostEqual(tmb["value"], 4.0)  # 4 counted / 1.0 Mb
        self.assertEqual(tmb["details"]["excluded"], {"CONSEQUENCE_NOT_COUNTED": 1, "GERMLINE_IN_MATCHED_NORMAL": 2})
        self.assertEqual(tmb["details"]["resolved_germline_mode"], "matched_normal_and_population_db")
        self.assertTrue(r["limitations"])

    def test_report_files_and_notices(self):
        r = run_pipeline(cfg_for("SAMPLE-TUMOR-002", self.td / "o"))
        rd = self.td / "o" / "reports"
        self.assertEqual({f["format"] for f in r["reports"]}, {"json", "csv", "tsv", "html", "pdf"})
        self.assertEqual((rd / "report.pdf").read_bytes()[:5], b"%PDF-")
        self.assertIn("Research use only", (rd / "report.html").read_text())
        self.assertIn("SYNTHETIC DEMONSTRATION DATA", (rd / "report.html").read_text())
        self.assertTrue((rd / "variants.csv").read_text().startswith("# Research use only"))
        rep = json.loads((rd / "report.json").read_text())
        self.assertIn("limitations", rep)
        self.assertNotIn("REPORTING", [s["name"] for s in rep["stages"]])

    def test_no_server_paths_leak_into_result(self):
        r = run_pipeline(cfg_for("SAMPLE-TUMOR-002", self.td / "o"))
        blob = json.dumps(r)
        self.assertNotIn(str(self.td), blob)
        self.assertNotIn(str(SYN), blob)

    def test_deterministic_stage_outputs(self):
        a = run_pipeline(cfg_for("SAMPLE-TUMOR-001", self.td / "a"))
        b = run_pipeline(cfg_for("SAMPLE-TUMOR-001", self.td / "b"))
        self.assertEqual([s["output_sha256"] for s in a["stages"] if s["name"] != "REPORTING"], [s["output_sha256"] for s in b["stages"] if s["name"] != "REPORTING"])
        self.assertEqual(a["config_snapshot_sha256"], b["config_snapshot_sha256"])

    def test_progress_callback_sees_every_stage_and_errors_are_isolated(self):
        seen = []
        run_pipeline(cfg_for("SAMPLE-TUMOR-002", self.td / "a"), on_stage=lambda n, st: seen.append((n, st)))
        self.assertEqual(len(seen), 16)
        self.assertEqual(seen[0], ("INGESTED", "RUNNING"))
        self.assertEqual(seen[-1], ("REPORTING", "SUCCEEDED"))

        def boom(n, st):
            raise RuntimeError("cb failure")
        self.assertEqual(run_pipeline(cfg_for("SAMPLE-TUMOR-002", self.td / "b"), on_stage=boom)["status"], "COMPLETED")

    def test_stage_records_have_provenance(self):
        r = run_pipeline(cfg_for("SAMPLE-TUMOR-001", self.td / "o"))
        for s in r["stages"]:
            self.assertTrue(s["tool"] and s["tool_version"] and s["input_fingerprint"] and s["started_at"] and s["finished_at"], s["name"])
        self.assertEqual(r["annotation_meta"]["tool"], "oncointerpret-genemodel")
        self.assertEqual(len(r["annotation_meta"]["model_sha256"]), 64)


class ResumeAndFailure(Base):
    def test_resume_reuses_unchanged_stages(self):
        out = self.td / "o"
        run_pipeline(cfg_for("SAMPLE-TUMOR-001", out))
        r2 = run_pipeline(cfg_for("SAMPLE-TUMOR-001", out), resume=True)
        self.assertEqual(r2["status"], "COMPLETED")
        self.assertTrue(all(s["reused"] for s in r2["stages"]))

    def test_injected_failure_then_resume_completes_without_redoing_earlier_stages(self):
        out = self.td / "o"
        r1 = run_pipeline(cfg_for("SAMPLE-TUMOR-001", out), inject_failure="ANNOTATING")
        self.assertEqual(r1["status"], "FAILED")
        st = {s["name"]: s["status"] for s in r1["stages"]}
        self.assertEqual((st["NORMALIZING"], st["ANNOTATING"], st["EVIDENCE_AGGREGATION"]), ("SUCCEEDED", "FAILED", "PENDING"))
        self.assertEqual(r1["error"]["code"], "INJECTED_FAILURE")
        r2 = run_pipeline(cfg_for("SAMPLE-TUMOR-001", out), resume=True)
        self.assertEqual(r2["status"], "COMPLETED")
        reused = {s["name"]: s["reused"] for s in r2["stages"]}
        self.assertTrue(reused["VALIDATING"] and reused["NORMALIZING"])
        self.assertFalse(reused["ANNOTATING"])
        self.assertEqual({s["name"]: s["attempt"] for s in r2["stages"]}["ANNOTATING"], 2)

    def test_changed_input_invalidates_resume(self):
        out = self.td / "o"
        vcf = self.td / "in.vcf"
        shutil.copy(SYN / "vcf" / "tumor_only_001.vcf", vcf)
        c = cfg_for("SAMPLE-TUMOR-001", out, vcf=vcf)
        k1 = run_fingerprint(c)
        run_pipeline(c)
        vcf.write_text(vcf.read_text() + "\n")
        self.assertNotEqual(k1, run_fingerprint(c))
        r = run_pipeline(c, resume=True)
        self.assertFalse(any(s["reused"] for s in r["stages"]))

    def test_changed_config_invalidates_resume(self):
        out = self.td / "o"
        run_pipeline(cfg_for("SAMPLE-TUMOR-001", out))
        c = cfg_for("SAMPLE-TUMOR-001", out)
        c["profile"]["qc"]["min_depth"] = 50
        r = run_pipeline(c, resume=True)
        self.assertFalse(r["stages"][1]["reused"])
        self.assertGreater(r["summary"]["by_filter_status"]["FILTERED"], 4)

    def test_invalid_vcf_fails_at_validation_with_issues_retained(self):
        for name, code in [("ref_mismatch.vcf", "E_REF_MISMATCH"), ("contig_length_mismatch.vcf", "E_CONTIG_LENGTH_MISMATCH"), ("truncated.vcf.gz", "E_CORRUPT_FILE")]:
            with self.subTest(name):
                r = run_pipeline(cfg_for("SAMPLE-TUMOR-001", self.td / name, vcf=SYN / "vcf" / "invalid" / name))
                self.assertEqual(r["status"], "FAILED")
                st = [s["status"] for s in r["stages"]]
                self.assertEqual(st[:3], ["SUCCEEDED", "FAILED", "PENDING"])
                self.assertEqual(r["error"]["code"], "VALIDATION_FAILED")
                self.assertIn(code, {i["code"] for i in r["validation"]["issues"]})
                self.assertEqual(r["variants"], [])

    def test_declared_build_mismatch_blocks_run(self):
        r = run_pipeline(cfg_for("SAMPLE-TUMOR-001", self.td / "o", reference_build="GRCh38"))
        self.assertEqual(r["status"], "FAILED")
        self.assertIn("E_BUILD_DECLARED_MISMATCH", r["error"]["details"]["codes"])

    def test_missing_normal_sample_blocks_run(self):
        r = run_pipeline(cfg_for("SAMPLE-TUMOR-002", self.td / "o", normal_sample="NOPE"))
        self.assertEqual(r["status"], "FAILED")

    def test_missing_input_file(self):
        r = run_pipeline(cfg_for("SAMPLE-TUMOR-001", self.td / "o", vcf=self.td / "nope.vcf"))
        self.assertEqual((r["status"], r["error"]["code"]), ("FAILED", "INPUT_NOT_FOUND"))

    def test_annotation_unavailable_can_degrade_explicitly(self):
        c = cfg_for("SAMPLE-TUMOR-002", self.td / "o")
        c["annotation"] = {"engine": "vep", "cache_dir": "/nonexistent", "cache_version": "0"}
        r = run_pipeline(copy.deepcopy(c))
        self.assertEqual((r["status"], r["error"]["code"]), ("FAILED", "ANNOTATOR_UNAVAILABLE"))
        c["profile"]["annotation_on_unavailable"] = "continue"
        r = run_pipeline(c)
        self.assertEqual(r["status"], "COMPLETED")
        self.assertEqual(r["biomarkers"][0]["status"], "NOT_COMPUTABLE")
        self.assertTrue(all(v["candidate_level"] in {"NOT_ASSESSED", "FILTERED_TECHNICAL"} for v in r["variants"]))

    def test_unexpected_exception_is_redacted(self):
        c = cfg_for("SAMPLE-TUMOR-001", self.td / "o")
        c["annotation"] = {"engine": "genemodel", "gff3": str(self.td / "missing.gff3")}
        r = run_pipeline(c)
        self.assertEqual(r["status"], "FAILED")
        self.assertEqual(r["error"]["code"], "UNEXPECTED_ERROR")
        self.assertNotIn(str(self.td), json.dumps(r["error"]))


VEP_FIELDS = "Allele|Consequence|IMPACT|SYMBOL|Gene|Feature_type|Feature|BIOTYPE|EXON|INTRON|HGVSc|HGVSp|Protein_position|Amino_acids|Codons|STRAND|CANONICAL|MANE_SELECT".split("|")


class VepParser(Base):
    """Format fixture hand-written to follow the documented `vep --vcf` layout. NOT real VEP output."""

    def test_parse_vep_vcf_uses_header_field_order(self):
        def row(**kw):
            d = dict.fromkeys(VEP_FIELDS, "")
            d.update(kw)
            return "|".join(d[f] for f in VEP_FIELDS)
        e1 = row(Allele="T", Consequence="splice_region_variant&missense_variant", IMPACT="MODERATE", SYMBOL="FAKEGENE", Gene="FG1", Feature_type="Transcript", Feature="FAKET2.1", BIOTYPE="protein_coding",
                 HGVSc="FAKET2.1:c.10C>T", HGVSp="FAKEP2.1:p.Arg4Cys", Protein_position="4", Amino_acids="R/C", Codons="Cgc/Tgc", STRAND="1", CANONICAL="")
        e2 = row(Allele="T", Consequence="stop_gained", IMPACT="HIGH", SYMBOL="FAKEGENE", Gene="FG1", Feature_type="Transcript", Feature="FAKET1.1", BIOTYPE="protein_coding",
                 HGVSc="FAKET1.1:c.9C>T", HGVSp="FAKEP1.1:p.Gln3Ter", Protein_position="3", Amino_acids="Q/*", STRAND="1", CANONICAL="YES")
        txt = ("##fileformat=VCFv4.2\n##VEP=\"v112\" time=\"2026-01-01 00:00:00\" cache=\"/data/homo_sapiens/112_GRCh38\" ensembl=112.0 assembly=\"GRCh38.p14\"\n"
               f"##INFO=<ID=CSQ,Number=.,Type=String,Description=\"Consequence annotations from Ensembl VEP. Format: {'|'.join(VEP_FIELDS)}\">\n"
               "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n" f"chr1\t100\tKEY1\tC\tT\t.\t.\tCSQ={e1},{e2}\n" "chr1\t200\tKEY2\tA\tG\t.\t.\t.\n")
        p = self.td / "vep.vcf"
        p.write_text(txt)
        meta, ann = parse_vep_vcf(p)
        self.assertEqual((meta["version"], meta["ensembl"]), ("v112", "112.0"))
        a = ann["KEY1"]
        self.assertTrue(a[0]["canonical"] and a[0]["most_severe"] == "stop_gained" and a[0]["hgvs_p"] == "p.Gln3Ter" and a[0]["hgvs_c"] == "c.9C>T")
        self.assertEqual(a[1]["consequences"], ["missense_variant", "splice_region_variant"])
        self.assertEqual(ann["KEY2"], [])  # no CSQ => empty (never fabricated)

    def test_command_is_an_argument_list_with_pins(self):
        v = VepAnnotator(cache_dir="/c", cache_version="112", assembly="GRCh38", fasta="/f.fa")
        cmd = v.build_command("in.vcf", "out.vcf")
        self.assertIsInstance(cmd, list)
        self.assertIn("--offline", cmd)
        self.assertEqual(cmd[cmd.index("--cache_version") + 1], "112")
        self.assertEqual(cmd[cmd.index("--assembly") + 1], "GRCh38")


class BcftoolsWrapper(Base):
    def fake_bcftools(self, body):
        d = self.td / "bin"
        d.mkdir(exist_ok=True)
        exe = d / "bcftools"
        exe.write_text("#!/bin/sh\n" + body)
        exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
        return str(d)

    def test_missing_tool_is_explicit(self):
        old = os.environ["PATH"]
        os.environ["PATH"] = str(self.td)
        try:
            self.assertIsNone(find_bcftools())
            with self.assertRaises(ToolUnavailable):
                bcftools_normalized_keys(SYN / "vcf" / "tumor_only_001.vcf", SYN / "reference" / "synthetic_mini.fa", "X")
        finally:
            os.environ["PATH"] = old

    def test_command_uses_check_ref_error_and_split(self):
        cmd = build_norm_command("bcftools", "a.vcf", "r.fa", "o.vcf")
        self.assertEqual(cmd[:2], ["bcftools", "norm"])
        self.assertIn("-any", cmd)
        self.assertEqual(cmd[cmd.index("-c") + 1], "e")

    def test_runner_cross_check_plumbing_with_FAKE_bcftools(self):
        """A shell stub that copies input->output. Proves the discordance gate works; it does NOT validate real bcftools behaviour."""
        script = 'out=""; prev=""; for a in "$@"; do if [ "$prev" = "-o" ]; then out="$a"; fi; prev="$a"; last="$a"; done\n[ "$1" = "--version" ] && echo "bcftools 1.99-fake" && exit 0\ncp "$last" "$out"\n'
        bindir = self.fake_bcftools(script)
        old = os.environ["PATH"]
        os.environ["PATH"] = bindir + os.pathsep + old
        try:
            # SNV-only paired file is already normalized => concordant
            c = cfg_for("SAMPLE-TUMOR-002", self.td / "ok")
            c["profile"]["normalizer"] = "bcftools"
            r = run_pipeline(c)
            self.assertEqual(r["status"], "COMPLETED")
            self.assertIn("bcftools-1.99-fake", [s for s in r["stages"] if s["name"] == "NORMALIZING"][0]["tool_version"])
            # tumor-only contains right-aligned indels => the copy stub is discordant => run must FAIL loudly
            c2 = cfg_for("SAMPLE-TUMOR-001", self.td / "bad")
            c2["profile"]["normalizer"] = "bcftools"
            r2 = run_pipeline(c2)
            self.assertEqual((r2["status"], r2["error"]["code"]), ("FAILED", "NORMALIZATION_DISCORDANT"))
        finally:
            os.environ["PATH"] = old

    def test_compare_key_sets(self):
        self.assertTrue(compare_key_sets({"a"}, {"a"})["concordant"])
        self.assertFalse(compare_key_sets({"a"}, {"b"})["concordant"])


class SyntheticData(unittest.TestCase):
    def test_generator_is_deterministic_and_manifest_matches(self):
        import hashlib
        import subprocess
        import sys
        root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as td:
            subprocess.run([sys.executable, str(root / "scripts" / "make_synthetic_data.py"), "--out", td], check=True, capture_output=True)
            diffs = []
            for p in sorted(Path(td).rglob("*")):
                if p.is_file() and not p.name.endswith(".fai"):
                    q = SYN / p.relative_to(td)
                    if not q.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != hashlib.sha256(q.read_bytes()).hexdigest():
                        diffs.append(str(p.relative_to(td)))
            self.assertEqual(diffs, [], "files differing from a fresh regeneration (manifest.yaml differs whenever any listed file does)")
        self.assertIn("NO real genomic", (SYN / "manifest.yaml").read_text())


if __name__ == "__main__":
    unittest.main()
