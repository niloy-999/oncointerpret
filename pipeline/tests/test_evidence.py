import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from pipeline.adapters.cohort import CohortProvider, hgvsp_to_short
from pipeline.adapters.evidence import ClinVarProvider, CivicProvider, GnomadProvider, LicensedSourceProvider, aggregate_evidence, derive_gene_drug
from pipeline.schemas.models import SourceFormatError
from pipeline.tests.helpers import ASSEMBLY, SYN, expected, reference

META = dict(assembly=ASSEMBLY, release_version="SYNTHETIC-FIXTURE-1", retrieved_at="2026-01-01T00:00:00+00:00")
E = SYN / "evidence"
NOW = datetime(2026, 2, 1, tzinfo=timezone.utc)


def key(name):
    v = expected()["variants"][name]
    return f"{ASSEMBLY}:{v['contig']}:{v['key_pos']}:{v['key_ref']}:{v['key_alt']}"


class Providers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref = reference()
        cls.cv = ClinVarProvider(E / "clinvar_synthetic.vcf", cls.ref, **META)
        cls.gn = GnomadProvider(E / "gnomad_synthetic.vcf", cls.ref, coverage="subset", **META)
        cls.ci = CivicProvider(E / "civic_variants.tsv", E / "civic_evidence.tsv", cls.ref, **META)

    def test_clinvar_record_fields_and_review_stars(self):
        r = self.cv.lookup(key("g1_missense"))[0]
        self.assertEqual((r["assertion"], r["review_stars"], r["source_record_id"]), ("Pathogenic", 2, "SYN0001"))
        self.assertEqual(self.cv.lookup(key("g1_stop"))[0]["review_stars"], 3)
        self.assertEqual(r["source_release"], "SYNTHETIC-FIXTURE-1")
        self.assertEqual(r["parser_version"], "1.0.0")

    def test_gnomad_af_and_absent(self):
        r = self.gn.lookup(key("g3_common_germline"))[0]
        self.assertAlmostEqual(r["payload"]["af"], 0.21)
        self.assertEqual(self.gn.lookup(key("g2_missense")), [])

    def test_civic_only_accepted_and_exact_match(self):
        recs = self.ci.lookup(key("g2_missense"))
        self.assertEqual([r["source_record_id"] for r in recs], ["EID9003"])  # 9006 is 'submitted'
        self.assertEqual(self.ci.lookup(key("g1_syn")), [])

    def test_indel_matched_after_renormalization(self):
        recs = self.ci.lookup(key("g3_frameshift_ins"))
        self.assertEqual(len(recs), 1)

    def test_assembly_mismatch_disables_source(self):
        p = ClinVarProvider(E / "clinvar_synthetic.vcf", None, **{**META, "assembly": "GRCh37"})
        info = p.info(ASSEMBLY, NOW)
        self.assertEqual(info["status"], "ASSEMBLY_MISMATCH")
        self.assertFalse(info["usable"])
        out = aggregate_evidence([{"key": key("g1_missense")}], [p], ASSEMBLY, NOW)
        self.assertEqual(out["evidence"], {})

    def test_stale_and_synthetic_flags(self):
        info = self.cv.info(ASSEMBLY, datetime(2027, 6, 1, tzinfo=timezone.utc))
        self.assertEqual(info["status"], "STALE")
        self.assertTrue(info["usable"])
        self.assertTrue(info["synthetic"])
        self.assertEqual(self.cv.info(ASSEMBLY, NOW)["status"], "AVAILABLE")

    def test_licensed_sources_never_return_records(self):
        p = LicensedSourceProvider("OncoKB", "https://example.org/terms", assembly=ASSEMBLY, token_present=True)
        i = p.info(ASSEMBLY, NOW)
        self.assertEqual((i["status"], i["usable"]), ("LICENSE_REQUIRED", False))
        self.assertEqual(p.lookup("anything"), [])

    def test_missing_file_is_unavailable_not_crash(self):
        p = GnomadProvider("/nonexistent/g.vcf", None, **META)
        self.assertEqual(p.info(ASSEMBLY, NOW)["status"], "UNAVAILABLE")

    def test_bad_format_fails_loudly(self):
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "v.tsv"
            bad.write_text("a\tb\n1\t2\n")
            with self.assertRaises(SourceFormatError):
                CivicProvider(bad, bad, None, **META)

    def test_provider_exception_is_isolated(self):
        class Boom(ClinVarProvider):
            def lookup(self, k):
                raise RuntimeError("x")
        p = Boom(E / "clinvar_synthetic.vcf", None, **META)
        out = aggregate_evidence([{"key": "k"}], [p, self.gn], ASSEMBLY, NOW)
        st = {s["name"]: s["status"] for s in out["sources"]}
        self.assertEqual(st["ClinVar"], "ERROR")
        self.assertEqual(st["gnomAD"], "AVAILABLE")

    def test_gene_drug_is_research_information(self):
        ev = {key("g1_missense"): self.ci.lookup(key("g1_missense"))}
        gd = derive_gene_drug(ev, {key("g1_missense"): [{"gene_symbol": "SYNG1"}]})
        self.assertEqual(len(gd), 1)
        self.assertEqual(gd[0]["therapy"], "DEMO-THERAPY-A")
        self.assertIn("not a treatment recommendation", gd[0]["notice"])


class Cohort(unittest.TestCase):
    def test_frequencies_with_denominator(self):
        c = CohortProvider(SYN / "cohort" / "synthetic_demo_study")
        r = c.lookup("SYNG1", "p.Arg40Gln")
        self.assertEqual((r["n_profiled"], r["n_gene_mutated"], r["n_protein_change"]), (50, 14, 6))
        self.assertAlmostEqual(r["gene_frequency"], 0.28)
        self.assertIsNone(c.lookup("SYNG1", "p.Gly80=")["n_protein_change"])
        self.assertEqual(c.lookup("NOGENE", None)["n_gene_mutated"], 0)

    def test_notation_conversion(self):
        self.assertEqual(hgvsp_to_short("p.Trp60Ter"), "p.W60*")
        self.assertIsNone(hgvsp_to_short("p.Lys61ArgfsTer5"))

    def test_missing_denominator_is_an_error(self):
        with tempfile.TemporaryDirectory() as td:
            Path(td, "meta_study.txt").write_text("cancer_study_identifier: x\n")
            Path(td, "data_mutations.txt").write_text("Hugo_Symbol\tTumor_Sample_Barcode\n")
            with self.assertRaises(SourceFormatError):
                CohortProvider(td)


if __name__ == "__main__":
    unittest.main()
