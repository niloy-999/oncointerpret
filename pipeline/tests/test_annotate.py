import unittest

from pipeline.stages.annotate import GeneModelAnnotator, translate, revcomp
from pipeline.tests.helpers import SYN, expected, reference


class AnnotatorAgainstDesignedTruth(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref = reference()
        cls.ann = GeneModelAnnotator(SYN / "annotation" / "synthetic_genes.gff3", cls.ref)
        cls.exp = expected()["variants"]

    def canonical(self, name):
        v = self.exp[name]
        res = self.ann.annotate_one(v["contig"], v["key_pos"], v["key_ref"], v["key_alt"])
        return next(a for a in res if a["canonical"]), res

    def test_every_designed_variant_matches_design(self):
        for name, v in self.exp.items():
            if v["gene"] is None:
                continue
            with self.subTest(variant=name):
                a, _ = self.canonical(name)
                self.assertEqual(a["gene_symbol"], v["gene"])
                self.assertEqual(a["consequence"], v["consequence"])
                self.assertEqual(a["hgvs_c"], v["hgvs_c"])
                if v.get("hgvs_p"):
                    self.assertEqual(a["hgvs_p"], v["hgvs_p"])
                if v.get("hgvs_p_prefix"):
                    self.assertTrue(a["hgvs_p"].startswith(v["hgvs_p_prefix"]) and "fs" in a["hgvs_p"], a["hgvs_p"])

    def test_multiallelic_alts_annotated_separately(self):
        for n in ("g1_multi_G", "g1_multi_T"):
            a, _ = self.canonical(n)
            self.assertEqual((a["hgvs_p"], a["consequence"]), (self.exp[n]["hgvs_p"], "missense_variant"))

    def test_intergenic_has_no_gene(self):
        v = self.exp["intergenic"]
        res = self.ann.annotate_one(v["contig"], v["pos"], v["ref"], v["alt"])
        self.assertEqual(res[0]["consequence"], "intergenic_variant")
        self.assertIsNone(res[0]["gene_symbol"])

    def test_impact_and_severity(self):
        a, _ = self.canonical("g1_stop")
        self.assertEqual(a["impact"], "HIGH")
        a, _ = self.canonical("g1_syn")
        self.assertEqual(a["impact"], "LOW")

    def test_minus_strand_codon_fields(self):
        a, _ = self.canonical("g2_missense")
        self.assertEqual(a["amino_acids"], "E/K")
        self.assertEqual(a["strand"], "-")
        self.assertEqual(a["protein_position"], 25)

    def test_unnormalized_input_is_rejected_by_ref_check_not_misannotated(self):
        # wrong REF for the position must raise rather than produce an annotation
        v = self.exp["g1_missense"]
        from pipeline.schemas.models import PipelineError
        with self.assertRaises(PipelineError):
            self.ann.annotate_one(v["contig"], v["key_pos"], "T" if v["key_ref"] != "T" else "A", "C")

    def test_translate_and_revcomp(self):
        self.assertEqual(translate("ATGGCCTAA"), "MA*")
        self.assertEqual(revcomp("ATGC"), "GCAT")

    def test_describe_records_model_checksum(self):
        d = self.ann.describe()
        self.assertEqual(len(d["model_sha256"]), 64)
        self.assertEqual(d["assembly"], "SYNTHETIC-MINI-1")


if __name__ == "__main__":
    unittest.main()
