"""Versioned, transparent candidate prioritization. This is AUTOMATED CANDIDATE PRIORITIZATION, not a clinical classification.

Tier hints are a simplified heuristic informed by AMP/ASCO/CAP tier concepts (Li et al. 2017); they are not tier assignments
and no compliance is claimed. Human review is stored separately.
"""
from __future__ import annotations

from typing import Any

from pipeline.schemas.models import CandidateLevel, FilterStatus, SampleType

RULESET_VERSION = "oncointerpret-rules-1.0.0"
DEFAULT_RULES: dict[str, Any] = {
    "common_af": 0.05, "rare_af": 0.001, "priority_genes": [], "high_threshold": 6, "candidate_threshold": 3,
    "impact_points": {"HIGH": 3, "MODERATE": 2, "LOW": 0, "MODIFIER": 0},
    "civic_level_points": {"A": 4, "B": 3, "C": 2, "D": 1, "E": 0}, "disease_match_bonus": 1,
    "clinvar_plp_points": 2, "clinvar_conflict_points": 1, "gene_list_points": 1, "absent_from_full_gnomad_points": 1,
}
NOTICE = "Automated candidate prioritization; not an expert-reviewed interpretation. Research use only."
TIER_BASIS = "Simplified heuristic informed by AMP/ASCO/CAP tier concepts; not a tier assignment; no guideline compliance is claimed."
_PLP = {"pathogenic", "likely pathogenic", "pathogenic/likely pathogenic"}
_BLB = {"benign", "likely benign", "benign/likely benign"}


def _norm(s: str | None) -> str:
    return (s or "").strip().lower()


def _disease_match(rec: dict[str, Any], sample: dict[str, Any]) -> bool:
    doid = rec["payload"].get("doid")
    if doid and sample.get("disease_ontology_id") and doid == sample["disease_ontology_id"]:
        return True
    return bool(rec.get("disease_context") and sample.get("tumor_type") and _norm(rec["disease_context"]) == _norm(sample["tumor_type"]))


def assess_variant(v: dict[str, Any], anns: list[dict[str, Any]], recs: list[dict[str, Any]], sample: dict[str, Any], sources: list[dict[str, Any]],
                   annotation_available: bool, rules: dict[str, Any] | None = None) -> dict[str, Any]:
    R = {**DEFAULT_RULES, **(rules or {})}
    reasons: list[dict[str, Any]] = []
    pts = 0

    def add(rid: str, text: str, p: int) -> None:
        nonlocal pts
        pts += p
        reasons.append({"rule_id": rid, "text": text, "points": p})

    base = {"rule_set_version": RULESET_VERSION, "notice": NOTICE, "tier_hint": None, "tier_hint_basis": None, "population_class": "NOT_ASSESSED",
            "evidence_state": "SOURCES_UNAVAILABLE" if not any(s["usable"] and s["kind"] == "variant" for s in sources) else ("EVIDENCE_AVAILABLE" if recs else "NO_EXTERNAL_EVIDENCE")}
    obs = v["observation"]
    if obs["filter_status"] == FilterStatus.FILTERED.value:
        return {**base, "candidate_level": CandidateLevel.FILTERED_TECHNICAL.value, "points": 0,
                "reasons": [{"rule_id": "R-QC-1", "text": "Technical filter(s) not passed: " + ", ".join(obs["filter_reasons"]) + " (variant retained, not discarded)", "points": 0}]}
    if not annotation_available or not anns:
        return {**base, "candidate_level": CandidateLevel.NOT_ASSESSED.value, "points": 0, "reasons": [{"rule_id": "R-ANN-0", "text": "No consequence annotation available; not assessed", "points": 0}]}
    a = anns[0]
    impact = a["impact"]
    add("R-CSQ-1", f"Consequence {a['consequence']} (impact {impact})", R["impact_points"].get(impact, 0))
    if a.get("gene_symbol") and a["gene_symbol"] in set(R["priority_genes"]):
        add("R-GENE-1", f"Gene {a['gene_symbol']} is in the configured priority gene list", R["gene_list_points"])
    # population frequency
    gn = next((r for r in recs if r["source"] == "gnomAD"), None)
    gsrc = next((s for s in sources if s["name"] == "gnomAD" and s["usable"]), None)
    common = False
    if gn and gn["payload"].get("af") is not None:
        af = gn["payload"]["af"]
        if af > R["common_af"]:
            common = True
            base["population_class"] = "COMMON"
            reasons.append({"rule_id": "R-POP-1", "text": f"Common in population snapshot (AF {af:.3g} > {R['common_af']}); low priority as a somatic candidate", "points": 0})
        else:
            base["population_class"] = "RARE" if af <= R["rare_af"] else "LOW_FREQUENCY"
            reasons.append({"rule_id": "R-POP-3", "text": f"Present in population snapshot (AF {af:.3g})", "points": 0})
    elif gsrc:
        if gsrc.get("coverage") == "full":
            base["population_class"] = "ABSENT"
            add("R-POP-2", "Absent from a full-coverage population snapshot", R["absent_from_full_gnomad_points"])
        else:
            reasons.append({"rule_id": "R-POP-4", "text": "Not found in a SUBSET population snapshot; absence is not interpretable", "points": 0})
    # ClinVar
    benign_like = False
    cv = [r for r in recs if r["source"] == "ClinVar"]
    for r in cv:
        s = _norm(r["assertion"])
        if s in _PLP:
            add("R-CV-1", f"ClinVar {r['assertion']} ({r['review_status']}) [{r['source_record_id']}]", R["clinvar_plp_points"])
        elif s in _BLB:
            benign_like = True
            reasons.append({"rule_id": "R-CV-2", "text": f"ClinVar {r['assertion']} ({r['review_status']}) [{r['source_record_id']}]", "points": 0})
        elif "conflicting" in s:
            add("R-CV-3", f"ClinVar conflicting classifications [{r['source_record_id']}]", R["clinvar_conflict_points"])
        else:
            reasons.append({"rule_id": "R-CV-4", "text": f"ClinVar {r['assertion']} [{r['source_record_id']}]", "points": 0})
    # curated cancer evidence (tumor samples)
    is_tumor = str(sample.get("sample_type")) == SampleType.TUMOR.value
    ev = [r for r in recs if r["evidence_category"] in {"THERAPEUTIC_ASSOCIATION", "PROGNOSTIC", "DIAGNOSTIC"} and r.get("direction") == "SUPPORTS"]
    best = None
    if ev and is_tumor:
        best = min(ev, key=lambda r: (r["evidence_level"] or "Z", not _disease_match(r, sample)))
        lvl = best["evidence_level"] or "E"
        add("R-EVID-1", f"{best['source']} {best['evidence_category'].lower().replace('_', ' ')} evidence level {lvl} [{best['source_record_id']}]", R["civic_level_points"].get(lvl, 0))
        if _disease_match(best, sample):
            add("R-EVID-2", "Evidence disease context matches the sample tumor type", R["disease_match_bonus"])
    # tier hint (tumor only)
    if is_tumor:
        pred = [r for r in ev if r["evidence_category"] == "THERAPEUTIC_ASSOCIATION"]
        matched = lambda r: _disease_match(r, sample)  # noqa: E731
        if benign_like or common:
            base["tier_hint"] = "IV-hint"
        elif any(r["evidence_level"] in {"A", "B"} and matched(r) for r in pred):
            base["tier_hint"] = "I-hint"
        elif any((r["evidence_level"] in {"A", "B"}) or (r["evidence_level"] in {"C", "D"} and matched(r)) for r in pred):
            base["tier_hint"] = "II-hint"
        elif impact in {"HIGH", "MODERATE"}:
            base["tier_hint"] = "III-hint"
        base["tier_hint_basis"] = TIER_BASIS if base["tier_hint"] else None
    base["disease_match"] = bool(best and _disease_match(best, sample))
    if common or benign_like:
        level = CandidateLevel.LOW_PRIORITY
    elif pts >= R["high_threshold"]:
        level = CandidateLevel.CANDIDATE_HIGH
    elif pts >= R["candidate_threshold"]:
        level = CandidateLevel.CANDIDATE
    elif impact in {"HIGH", "MODERATE"}:
        level = CandidateLevel.INSUFFICIENT_EVIDENCE
        reasons.append({"rule_id": "R-INS-1", "text": "Potentially protein-altering but no supporting external evidence; insufficient evidence to prioritize", "points": 0})
    else:
        level = CandidateLevel.LOW_PRIORITY
    return {**base, "candidate_level": level.value, "points": pts, "reasons": reasons}


def prioritize(variants: list[dict[str, Any]], annotations: dict[str, list[dict[str, Any]]], evidence: dict[str, list[dict[str, Any]]], sample: dict[str, Any],
               sources: list[dict[str, Any]], annotation_available: bool, rules: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    return {v["key"]: assess_variant(v, annotations.get(v["key"], []), evidence.get(v["key"], []), sample, sources, annotation_available, rules) for v in variants}
