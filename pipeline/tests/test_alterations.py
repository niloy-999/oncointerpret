import tempfile
import unittest
from pathlib import Path

from pipeline.adapters.alterations import IMPORT_NOTE, UnsupportedAlterationType, import_alterations
from pipeline.schemas.models import SourceFormatError


class Alterations(unittest.TestCase):
    def tsv(self, text):
        d = tempfile.mkdtemp()
        p = Path(d) / "x.tsv"
        p.write_text(text)
        return p

    def test_cnv_import_carries_provenance_and_disclaimer(self):
        p = self.tsv("chrom\tstart\tend\tcaller\tcaller_version\tcopy_number\tlog2_ratio\nchrS1\t100\t900\tFAKE-CALLER\t1.2\t4\t\nchrS1\t2000\t2500\tFAKE-CALLER\t1.2\t\t-0.9\n")
        r = import_alterations(p, "cnv", assembly="SYNTHETIC-MINI-1")
        self.assertEqual((r["n_records"], r["provenance"]["caller"], r["provenance"]["caller_version"]), (2, "FAKE-CALLER", "1.2"))
        self.assertEqual(r["provenance"]["note"], IMPORT_NOTE)
        self.assertEqual((r["records"][0]["copy_number"], r["records"][1]["log2_ratio"]), (4.0, -0.9))

    def test_cnv_requires_a_value_never_infers(self):
        p = self.tsv("chrom\tstart\tend\tcaller\tcaller_version\nchrS1\t100\t900\tC\t1\n")
        with self.assertRaises(SourceFormatError):
            import_alterations(p, "CNV", assembly="A")

    def test_provenance_is_mandatory_and_consistent(self):
        with self.assertRaises(SourceFormatError):
            import_alterations(self.tsv("chrom\tstart\tend\tcopy_number\nchrS1\t1\t5\t3\n"), "CNV", assembly="A")
        with self.assertRaises(SourceFormatError):
            import_alterations(self.tsv("chrom\tstart\tend\tcaller\tcaller_version\tcopy_number\nchrS1\t1\t5\tA\t1\t3\nchrS1\t7\t9\tB\t1\t3\n"), "CNV", assembly="A")

    def test_bad_intervals(self):
        with self.assertRaises(SourceFormatError):
            import_alterations(self.tsv("chrom\tstart\tend\tcaller\tcaller_version\tcopy_number\nchrS1\t50\t10\tC\t1\t3\n"), "CNV", assembly="A")

    def test_fusion_import(self):
        p = self.tsv("gene_a\tgene_b\tcaller\tcaller_version\tsupporting_reads\nSYNG1\tSYNG2\tFAKE-FUSION\t0.3\t12\n")
        r = import_alterations(p, "FUSION", assembly="A")
        self.assertEqual((r["records"][0]["gene_b"], r["records"][0]["supporting_reads"]), ("SYNG2", 12))
        with self.assertRaises(SourceFormatError):
            import_alterations(self.tsv("gene_a\tgene_b\tcaller\tcaller_version\n\tSYNG2\tC\t1\n"), "FUSION", assembly="A")

    def test_unsupported_kinds_fail_safely(self):
        for kind in ("SV", "methylation", ""):
            with self.assertRaises(UnsupportedAlterationType):
                import_alterations(self.tsv("a\n"), kind, assembly="A")


if __name__ == "__main__":
    unittest.main()
