import unittest

from pipeline.stages.biomarkers import compute_tmb, hrd_result, msi_result
from pipeline.stages.prioritize import assess_variant

SRC_G = {"name": "gnomAD", "kind": "variant", "usable": True, "coverage": "subset", "status": "AVAILABLE"}
SRC_C = {"name": "CIViC", "kind": "variant", "usable": True, "coverage": "subset", "status": "AVAILABLE"}


def var(key="k1", vc="SNV", status="PASS", normal=None, reasons=()):
    return {"key": key, "variant_class": vc, "observation": {"filter_status": status, "filter_reasons": list(reasons), "normal": normal}}


def ann(cons="missense_variant", impact="MODERATE", gene="G"):
    return {"gene_symbol": gene, "consequence": cons, "consequences": cons.split("&"), "most_severe": cons.split("&")[0], "impact": impact}


TUMOR = {"sample_code": "S", "sample_type": "TUMOR", "callable_bases": 2_000_000, "tumor_type": "T", "disease_ontology_id": "D:1", "normal_sample": None}


class TMB(unittest.TestCase):
    def test_not_computable_cases(self):
        cases = [({**TUMOR, "callable_bases": None}, "territory"), ({**TUMOR, "sample_type": "NORMAL"}, "tumor"), ({**TUMOR, "callable_bases": 0}, "positive"), ({**TUMOR, "callable_bases": 4e9}, "genome size")]
        for s, frag in cases:
            r = compute_tmb(s, [var()], {"k1": [ann()]}, {}, [SRC_G], True)
            self.assertEqual(r["status"], "NOT_COMPUTABLE")
            self.assertIn(frag, r["reason"])
            self.assertIsNone(r["value"])

    def test_no_annotation_blocks(self):
        self.assertEqual(compute_tmb(TUMOR, [var()], {}, {}, [SRC_G], False)["status"], "NOT_COMPUTABLE")

    def test_no_germline_input_blocks_unless_acknowledged(self):
        r = compute_tmb(TUMOR, [var()], {"k1": [ann()]}, {}, [], True)
        self.assertEqual(r["status"], "NOT_COMPUTABLE")
        self.assertIn("none_acknowledged", r["reason"])
        r = compute_tmb(TUMOR, [var()], {"k1": [ann()]}, {}, [], True, {"germline_handling": "none_acknowledged"})
        self.assertEqual((r["status"], r["value"]), ("AVAILABLE", 0.5))
        self.assertTrue(any("overestimated" in l for l in r["limitations"]))

    def test_policy_counting_and_exclusions(self):
        vs = [var("a"), var("b", status="FILTERED"), var("c"), var("d", vc="DEL"), var("e"), var("f")]
        an = {"a": [ann()], "b": [ann()], "c": [ann("synonymous_variant", "LOW")], "d": [ann("frameshift_variant", "HIGH")], "e": [ann()], "f": []}
        ev = {"e": [{"source": "gnomAD", "payload": {"af": 0.2}}]}
        r = compute_tmb(TUMOR, vs, an, ev, [SRC_G], True, {"germline_handling": "population_db"})
        self.assertEqual(r["details"]["numerator"], 2)  # a (missense) + d (frameshift)
        self.assertEqual(r["details"]["excluded"], {"FILTERED_TECHNICAL": 1, "CONSEQUENCE_NOT_COUNTED": 1, "GERMLINE_POPULATION_AF": 1, "NON_CODING_OR_UNANNOTATED": 1})
        self.assertAlmostEqual(r["value"], 1.0)  # 2 / 2.0 Mb
        r2 = compute_tmb(TUMOR, vs, an, ev, [SRC_G], True, {"germline_handling": "population_db", "include_indels": False})
        self.assertEqual(r2["details"]["numerator"], 1)

    def test_matched_normal_exclusion_and_unevaluable_note(self):
        n_hit = {"evaluable": True, "alt_detected": True}
        n_ok = {"evaluable": True, "alt_detected": False}
        n_low = {"evaluable": False, "alt_detected": False}
        vs = [var("a", normal=n_hit), var("b", normal=n_ok), var("c", normal=n_low)]
        an = {k: [ann()] for k in "abc"}
        r = compute_tmb({**TUMOR, "normal_sample": "N"}, vs, an, {}, [], True, {"germline_handling": "matched_normal"})
        self.assertEqual(r["details"]["numerator"], 2)
        self.assertTrue(any("no evaluable matched-normal" in l for l in r["limitations"]))

    def test_explicit_mode_requires_inputs(self):
        r = compute_tmb(TUMOR, [var()], {"k1": [ann()]}, {}, [SRC_G], True, {"germline_handling": "matched_normal"})
        self.assertEqual(r["status"], "NOT_COMPUTABLE")

    def test_subset_snapshot_limitation_and_reference_threshold_is_descriptive(self):
        r = compute_tmb(TUMOR, [var()], {"k1": [ann()]}, {}, [SRC_G], True, {"germline_handling": "population_db", "reference_threshold": {"value": 10}})
        self.assertTrue(any("SUBSET" in l for l in r["limitations"]))
        self.assertEqual(r["details"]["reference_threshold"]["relation"], "below")
        self.assertNotIn("high", str(r["details"]["reference_threshold"]).lower())


class MSI_HRD(unittest.TestCase):
    GOOD = {"tool_name": "MSIsensor-pro", "tool_version": "1.2", "input_type": "BAM", "score": 3.1, "threshold": 20.0, "category": "MSS", "qc_pass": True}

    def test_never_inferred(self):
        r = msi_result(None)
        self.assertEqual(r["status"], "NOT_AVAILABLE")
        self.assertIsNone(r["value"])
        self.assertIn("cannot be inferred", r["reason"])

    def test_valid_import(self):
        r = msi_result(self.GOOD, "S")
        self.assertEqual((r["status"], r["value"], r["details"]["category"]), ("AVAILABLE", 3.1, "MSS"))
        self.assertEqual(r["details"]["provenance"], "IMPORTED")

    def test_invalid_and_failed_qc(self):
        self.assertEqual(msi_result({**self.GOOD, "category": "HIGH"})["status"], "FAILED")
        self.assertEqual(msi_result({k: v for k, v in self.GOOD.items() if k != "tool_version"})["status"], "FAILED")
        self.assertEqual(msi_result({**self.GOOD, "qc_pass": False})["status"], "NOT_COMPUTABLE")
        self.assertEqual(msi_result({**self.GOOD, "sample_code": "OTHER"}, "S")["status"], "FAILED")

    def test_hrd_not_available(self):
        self.assertEqual(hrd_result()["status"], "NOT_AVAILABLE")


class Prioritize(unittest.TestCase):
    def rec(self, source, **kw):
        base = {"source": source, "source_record_id": "R1", "evidence_category": None, "evidence_level": None, "assertion": None, "review_status": "x", "direction": None, "disease_context": None, "payload": {}}
        base.update(kw)
        return base

    def go(self, v=None, anns=None, recs=(), sample=TUMOR, sources=(SRC_G, SRC_C), avail=True, rules=None):
        return assess_variant(v or var(), [ann()] if anns is None else anns, list(recs), sample, list(sources), avail, rules)

    def test_filtered_variants_are_retained_with_reasons(self):
        a = self.go(var(status="FILTERED", reasons=["LOW_DEPTH"]))
        self.assertEqual(a["candidate_level"], "FILTERED_TECHNICAL")
        self.assertIn("LOW_DEPTH", a["reasons"][0]["text"])

    def test_no_annotation_not_assessed(self):
        self.assertEqual(self.go(avail=False)["candidate_level"], "NOT_ASSESSED")
        self.assertEqual(self.go(anns=[])["candidate_level"], "NOT_ASSESSED")

    def test_missense_without_evidence_is_insufficient(self):
        a = self.go()
        self.assertEqual((a["candidate_level"], a["points"]), ("INSUFFICIENT_EVIDENCE", 2))
        self.assertEqual(a["tier_hint"], "III-hint")

    def test_common_population_and_benign_are_low_priority(self):
        a = self.go(recs=[self.rec("gnomAD", payload={"af": 0.2})])
        self.assertEqual((a["candidate_level"], a["population_class"], a["tier_hint"]), ("LOW_PRIORITY", "COMMON", "IV-hint"))
        a = self.go(recs=[self.rec("ClinVar", assertion="Likely benign")])
        self.assertEqual((a["candidate_level"], a["tier_hint"]), ("LOW_PRIORITY", "IV-hint"))

    def test_levels_and_tier_hint_with_matching_disease(self):
        r = self.rec("CIViC", evidence_category="THERAPEUTIC_ASSOCIATION", evidence_level="B", direction="SUPPORTS", disease_context="T", payload={"doid": "D:1"})
        a = self.go(recs=[r])
        self.assertEqual((a["points"], a["candidate_level"], a["tier_hint"]), (2 + 3 + 1, "CANDIDATE_HIGH", "I-hint"))
        r2 = {**r, "disease_context": "Other", "payload": {"doid": "D:9"}}
        a = self.go(recs=[r2])
        self.assertEqual((a["points"], a["tier_hint"], a["disease_match"]), (5, "II-hint", False))

    def test_does_not_support_direction_scores_nothing(self):
        r = self.rec("CIViC", evidence_category="THERAPEUTIC_ASSOCIATION", evidence_level="A", direction="DOES_NOT_SUPPORT")
        self.assertEqual(self.go(recs=[r])["points"], 2)

    def test_germline_sample_gets_no_somatic_tier_hint_or_civic_points(self):
        r = self.rec("CIViC", evidence_category="THERAPEUTIC_ASSOCIATION", evidence_level="A", direction="SUPPORTS")
        a = self.go(recs=[r], sample={**TUMOR, "sample_type": "GERMLINE"})
        self.assertIsNone(a["tier_hint"])
        self.assertEqual(a["points"], 2)

    def test_absence_from_subset_snapshot_gives_no_rarity_points_but_full_does(self):
        self.assertEqual(self.go()["points"], 2)
        full = {**SRC_G, "coverage": "full"}
        self.assertEqual(self.go(sources=[full])["points"], 3)

    def test_evidence_state_when_no_sources(self):
        self.assertEqual(self.go(sources=[])["evidence_state"], "SOURCES_UNAVAILABLE")

    def test_every_assessment_has_notice_and_version(self):
        a = self.go()
        self.assertIn("not an expert-reviewed", a["notice"])
        self.assertTrue(a["rule_set_version"].startswith("oncointerpret-rules-"))


if __name__ == "__main__":
    unittest.main()
