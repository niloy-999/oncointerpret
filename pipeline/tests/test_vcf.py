import gzip
import shutil
import tempfile
import unittest
from pathlib import Path

from pipeline.adapters.reference import FastaReference, GRCH37_LENGTHS, GRCH38_LENGTHS, detect_build
from pipeline.adapters.vcf import read_vcf, sample_metrics, validate_vcf
from pipeline.tests.helpers import ASSEMBLY, SYN, reference

V = SYN / "vcf"


def codes(rep):
    return set(rep.issue_counts)


class ValidateFixtures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref = reference()

    def test_valid_files_pass(self):
        for f in ("tumor_only_001.vcf", "tumor_normal_002.vcf"):
            rep = validate_vcf(V / f, reference=self.ref, declared_build=ASSEMBLY, vcf_sample_name=None if f.startswith("tumor_only") else "SAMPLE-TUMOR-002")
            self.assertTrue(rep.ok, rep.errors)
            self.assertEqual(len(rep.sha256), 64)

    def test_invalid_fixtures_report_expected_codes(self):
        expect = {"missing_header.vcf": {"E_NO_FILEFORMAT", "E_NO_COLUMN_LINE"}, "contig_length_mismatch.vcf": {"E_CONTIG_LENGTH_MISMATCH"}, "ref_mismatch.vcf": {"E_REF_MISMATCH"},
                  "malformed_line.vcf": {"E_BAD_POS"}, "unknown_contig.vcf": {"E_UNKNOWN_CONTIG"}, "truncated.vcf.gz": {"E_CORRUPT_FILE"}}
        for name, want in expect.items():
            with self.subTest(file=name):
                rep = validate_vcf(V / "invalid" / name, reference=self.ref, declared_build=ASSEMBLY)
                self.assertFalse(rep.ok)
                self.assertTrue(want <= codes(rep), (name, codes(rep)))

    def test_declared_build_mismatch_blocks(self):
        rep = validate_vcf(V / "tumor_only_001.vcf", reference=self.ref, declared_build="GRCh38")
        self.assertIn("E_BUILD_DECLARED_MISMATCH", codes(rep))

    def test_empty_file(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "e.vcf"
            p.write_bytes(b"")
            self.assertIn("E_EMPTY_FILE", codes(validate_vcf(p, reference=self.ref)))

    def test_gzip_detected_by_magic_not_extension(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "x.txt"  # misleading extension on purpose
            with gzip.open(p, "wb") as fh:
                fh.write((V / "tumor_only_001.vcf").read_bytes())
            self.assertTrue(validate_vcf(p, reference=self.ref, declared_build=ASSEMBLY).ok)

    def test_multi_sample_requires_explicit_choice(self):
        rep = validate_vcf(V / "tumor_normal_002.vcf", reference=self.ref)
        self.assertIn("E_SAMPLE_AMBIGUOUS", codes(rep))
        rep = validate_vcf(V / "tumor_normal_002.vcf", reference=self.ref, vcf_sample_name="NOPE")
        self.assertIn("E_SAMPLE_NOT_FOUND", codes(rep))

    def test_unsupported_alleles_are_reported_not_dropped_silently(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "sv.vcf"
            lines = (V / "tumor_only_001.vcf").read_text().splitlines()
            hdr = [l for l in lines if l.startswith("#")]
            p.write_text("\n".join(hdr + ["chrS1\t1100\t.\tA\t<DEL>\t50\tPASS\t.\tGT:AD:DP\t0/1:5,5:10"]) + "\n")
            rep = validate_vcf(p, reference=self.ref, declared_build=ASSEMBLY)
            self.assertEqual(rep.n_unsupported_alleles, 1)
            self.assertIn("W_UNSUPPORTED_ALLELE", codes(rep))

    def test_contig_alias_is_warned_and_recorded(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "a.vcf"
            txt = (V / "tumor_normal_002.vcf").read_text().replace("chrS1", "S1")  # no 'chr' prefix style
            txt = "\n".join(l for l in txt.splitlines() if not l.startswith("##contig"))
            p.write_text(txt + "\n")
            # 'S1' resolves to 'chrS1' by prefix aliasing
            rep = validate_vcf(p, reference=self.ref, vcf_sample_name="SAMPLE-TUMOR-002")
            self.assertTrue(rep.ok, rep.errors)
            self.assertTrue(rep.contig_alias_used)
            self.assertIn("W_CONTIG_NAME_ALIASED", codes(rep))
            rep2 = validate_vcf(p, reference=self.ref, vcf_sample_name="SAMPLE-TUMOR-002", allow_contig_alias=False)
            self.assertIn("E_UNKNOWN_CONTIG", codes(rep2))


class BuildDetection(unittest.TestCase):
    def test_signatures(self):
        self.assertEqual(detect_build({"chr1": 248956422, "chr2": 242193529})[0], "GRCh38")
        self.assertEqual(detect_build({"1": 249250621, "2": 243199373})[0], "GRCh37")
        self.assertIsNone(detect_build({"chr1": 12345})[0])
        self.assertIsNone(detect_build({"chr1": None})[0])
        self.assertIsNone(detect_build({"chr1": 248956422, "chr2": 243199373})[0])  # mixed => no decision

    def test_tables_are_distinct_and_complete(self):
        self.assertEqual(set(GRCH37_LENGTHS), set(GRCH38_LENGTHS))
        self.assertEqual(len(GRCH38_LENGTHS), 24)
        self.assertTrue(all(GRCH37_LENGTHS[k] != GRCH38_LENGTHS[k] for k in GRCH38_LENGTHS))

    def test_grch37_vcf_against_grch38_reference_is_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            fa = Path(td) / "r.fa"
            fa.write_text(">chr1\n" + "ACGT" * 25 + "\n")
            ref = FastaReference(fa, "GRCh38")
            vcf = Path(td) / "v.vcf"
            vcf.write_text("##fileformat=VCFv4.2\n##contig=<ID=chr1,length=249250621>\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\nchr1\t5\t.\tC\tT\t50\tPASS\t.\n")
            rep = validate_vcf(vcf, reference=ref, declared_build="GRCh38")
            self.assertIn("E_BUILD_MISMATCH", codes(rep))
            self.assertFalse(rep.ok)


class Metrics(unittest.TestCase):
    def rec(self, fmt, val):
        import tempfile as t
        with t.TemporaryDirectory() as td:
            p = Path(td) / "m.vcf"
            p.write_text(f"##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS\nchrS1\t10\t.\tA\tG,T\t5\tPASS\t.\t{fmt}\t{val}\n")
            _h, it = read_vcf(p)
            try:
                return next(it)
            finally:
                it.close()

    def test_ad_dp_hierarchy_and_multiallelic(self):
        r = self.rec("GT:AD:DP", "0/1/2:50,20,10:90")
        m1, m2 = sample_metrics(r, "S", 0), sample_metrics(r, "S", 1)
        self.assertEqual((m1["alt_depth"], m2["alt_depth"], m1["depth"]), (20, 10, 90))
        self.assertAlmostEqual(m1["vaf"], 20 / 80)
        self.assertEqual(m1["vaf_source"], "AD")

    def test_format_af_fallback_and_missing_not_invented(self):
        r = self.rec("GT:AF:DP", "0/1:0.2,0.1:100")
        self.assertEqual((sample_metrics(r, "S", 1)["vaf"], sample_metrics(r, "S", 1)["vaf_source"]), (0.1, "FORMAT_AF"))
        r = self.rec("GT", "0/1")
        m = sample_metrics(r, "S", 0)
        self.assertEqual((m["vaf"], m["depth"]), (None, None))

    def test_no_call(self):
        self.assertTrue(sample_metrics(self.rec("GT:AD:DP", "./.:.:."), "S", 0)["no_call"])


if __name__ == "__main__":
    unittest.main()
