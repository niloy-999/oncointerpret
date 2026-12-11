"""Biomarkers. TMB only with a declared callable territory + explicit policy; MSI only from an imported tool result."""
from __future__ import annotations

from collections import Counter
from typing import Any

from pipeline.schemas.models import BiomarkerStatus, FilterStatus, SampleType

TMB_METHOD, TMB_VERSION = "oncointerpret-tmb", "1.0.0"
MSI_METHOD = "imported-msi-result"
PROTEIN_ALTERING = ["missense_variant", "stop_gained", "stop_lost", "start_lost", "frameshift_variant", "inframe_insertion", "inframe_deletion",
                    "protein_altering_variant", "splice_acceptor_variant", "splice_donor_variant"]
DEFAULT_TMB_POLICY: dict[str, Any] = {
    "counted_consequences": PROTEIN_ALTERING, "include_indels": True, "require_filter_pass": True,
    "germline_handling": "auto",  # auto | matched_normal | population_db | matched_normal_and_population_db | none_acknowledged
    "population_af_threshold": 0.001, "reference_threshold": None,  # e.g. {"value": 10, "label": "configured reference threshold"}
}
MODES = {"auto", "matched_normal", "population_db", "matched_normal_and_population_db", "none_acknowledged"}
MSI_CATEGORIES = {"MSI-H", "MSS", "MSI-L", "INDETERMINATE"}


def _result(btype: str, status: BiomarkerStatus, *, value: float | None = None, unit: str | None = None, method: str, version: str, reason: str | None = None,
            parameters: dict[str, Any] | None = None, limitations: list[str] | None = None, details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"biomarker_type": btype, "status": status.value, "value": value, "unit": unit, "method": method, "method_version": version, "reason": reason,
            "parameters": parameters or {}, "limitations": limitations or [], "details": details or {}}


def compute_tmb(sample: dict[str, Any], variants: list[dict[str, Any]], annotations: dict[str, list[dict[str, Any]]], evidence: dict[str, list[dict[str, Any]]],
                sources: list[dict[str, Any]], annotation_available: bool, policy: dict[str, Any] | None = None) -> dict[str, Any]:
    pol = {**DEFAULT_TMB_POLICY, **(policy or {})}
    params = {"policy": pol, "assay_type": sample.get("assay_type"), "panel_name": sample.get("panel_name"), "callable_bases": sample.get("callable_bases")}

    def nc(reason: str) -> dict[str, Any]:
        return _result("TMB", BiomarkerStatus.NOT_COMPUTABLE, method=TMB_METHOD, version=TMB_VERSION, reason=reason, parameters=params)

    if str(sample.get("sample_type")) != SampleType.TUMOR.value:
        return nc("TMB is defined for tumor samples only")
    cb = sample.get("callable_bases")
    if cb is None:
        return nc("callable territory (callable_bases) is not defined for this sample/assay; TMB requires a documented denominator")
    if not isinstance(cb, (int, float)) or cb <= 0 or cb > 3.2e9:
        return nc("callable_bases must be a positive number no larger than the human genome size")
    if pol["germline_handling"] not in MODES or not pol["counted_consequences"]:
        return nc("TMB policy is incomplete or invalid (germline_handling / counted_consequences)")
    if not annotation_available:
        return nc("no consequence annotation is available; the non-synonymous inclusion policy cannot be applied")
    normal_ok = bool(sample.get("normal_sample")) and any((v["observation"].get("normal") or {}).get("evaluable") for v in variants)
    pop_ok = any(s["name"] == "gnomAD" and s["usable"] for s in sources)
    mode = pol["germline_handling"]
    if mode == "auto":
        mode = "matched_normal_and_population_db" if normal_ok and pop_ok else "matched_normal" if normal_ok else "population_db" if pop_ok else None
        if mode is None:
            return nc("no germline-filtering input is available (no evaluable matched normal and no usable population-frequency source); set germline_handling to 'none_acknowledged' to compute an explicitly unfiltered tumor-only estimate")
    if "matched_normal" in mode and not normal_ok:
        return nc("policy requires a matched normal but no evaluable normal data are present")
    if "population_db" in mode and not pop_ok:
        return nc("policy requires a usable population-frequency source (gnomAD) but none is available for this assembly")
    use_normal, use_pop = "matched_normal" in mode, "population_db" in mode
    counted_set = set(pol["counted_consequences"])
    excl: Counter[str] = Counter()
    numerator_keys: list[str] = []
    normal_not_eval = 0
    for v in variants:
        obs = v["observation"]
        if pol["require_filter_pass"] and obs["filter_status"] != FilterStatus.PASS.value:
            excl["FILTERED_TECHNICAL"] += 1
            continue
        if not pol["include_indels"] and v["variant_class"] not in {"SNV", "MNV"}:
            excl["VARIANT_CLASS_NOT_COUNTED"] += 1
            continue
        anns = [a for a in annotations.get(v["key"], []) if a.get("gene_symbol")]
        if not anns:
            excl["NON_CODING_OR_UNANNOTATED"] += 1
            continue
        a = anns[0]  # canonical transcript first (annotators sort canonical first)
        if not counted_set & set(a["consequences"]):
            excl["CONSEQUENCE_NOT_COUNTED"] += 1
            continue
        if use_normal:
            nm = obs.get("normal") or {}
            if nm.get("alt_detected"):
                excl["GERMLINE_IN_MATCHED_NORMAL"] += 1
                continue
            if not nm.get("evaluable"):
                normal_not_eval += 1
        if use_pop:
            af = next((r["payload"].get("af") for r in evidence.get(v["key"], []) if r["source"] == "gnomAD" and r["payload"].get("af") is not None), None)
            if af is not None and af > pol["population_af_threshold"]:
                excl["GERMLINE_POPULATION_AF"] += 1
                continue
        numerator_keys.append(v["key"])
    mb = cb / 1e6
    value = len(numerator_keys) / mb
    lim = ["Callable territory is a user-declared value and is not verified against an assay BED file.",
           "TMB values are not comparable across assays, territories, or inclusion policies; thresholds are assay-specific.",
           f"Germline handling mode: {mode}."]
    if mode == "none_acknowledged":
        lim.append("No germline filtering was applied: tumor-only values are expected to be overestimated.")
    if use_pop:
        gs = next(s for s in sources if s["name"] == "gnomAD")
        if gs.get("coverage") != "full":
            lim.append("Population filtering used a SUBSET snapshot: absence from the snapshot does not exclude a germline variant.")
    if normal_not_eval:
        lim.append(f"{normal_not_eval} counted variant(s) had no evaluable matched-normal coverage and could not be germline-checked.")
    if len(numerator_keys) < 5:
        lim.append("Very few counted variants: the estimate has high statistical uncertainty.")
    details = {"numerator": len(numerator_keys), "denominator_bases": cb, "denominator_mb": mb, "counted_variant_keys": numerator_keys, "excluded": dict(excl),
               "resolved_germline_mode": mode, "variants_considered": len(variants), "scope": f"{sample.get('assay_type') or 'assay n/a'} / {sample.get('panel_name') or 'panel n/a'}"}
    rt = pol.get("reference_threshold")
    if rt:
        details["reference_threshold"] = {"value": rt["value"], "label": rt.get("label", "configured reference threshold"), "relation": "at_or_above" if value >= rt["value"] else "below", "unit": "mutations/Mb"}
    return _result("TMB", BiomarkerStatus.AVAILABLE, value=value, unit="mutations/Mb", method=TMB_METHOD, version=TMB_VERSION, parameters={**params, "resolved_germline_mode": mode}, limitations=lim, details=details)


def msi_result(imported: dict[str, Any] | None, sample_code: str | None = None) -> dict[str, Any]:
    """MSI is NEVER inferred from a small-variant VCF. Only a validated upstream tool result may be imported."""
    if imported is None:
        return _result("MSI", BiomarkerStatus.NOT_AVAILABLE, method=MSI_METHOD, version="n/a",
                       reason="No MSI tool result was supplied. MSI cannot be inferred from a small-variant VCF; import the output of a dedicated MSI method (e.g. MSIsensor-pro, MSIsensor2, mSINGS) with its QC.",
                       limitations=["MSI status requires a validated upstream method and suitable input data."])
    req = ["tool_name", "tool_version", "input_type", "score", "threshold", "category", "qc_pass"]
    missing = [k for k in req if imported.get(k) in (None, "")]
    cat = str(imported.get("category", "")).upper()
    if missing or cat not in MSI_CATEGORIES or not isinstance(imported.get("score"), (int, float)) or not isinstance(imported.get("threshold"), (int, float)):
        return _result("MSI", BiomarkerStatus.FAILED, method=MSI_METHOD, version=str(imported.get("tool_version", "n/a")),
                       reason=f"MSI import rejected: missing/invalid fields {missing or ['score/threshold/category']}; required {req}; category must be one of {sorted(MSI_CATEGORIES)}")
    if imported.get("sample_code") and sample_code and imported["sample_code"] != sample_code:
        return _result("MSI", BiomarkerStatus.FAILED, method=MSI_METHOD, version=str(imported["tool_version"]), reason="MSI import sample_code does not match this sample")
    params = {k: imported.get(k) for k in ("tool_name", "tool_version", "input_type", "threshold", "qc_pass", "qc_notes", "imported_at", "source_file_sha256")}
    if not imported["qc_pass"]:
        return _result("MSI", BiomarkerStatus.NOT_COMPUTABLE, method=imported["tool_name"], version=str(imported["tool_version"]), reason="Upstream MSI tool reported failed QC; result not used", parameters=params)
    return _result("MSI", BiomarkerStatus.AVAILABLE, value=float(imported["score"]), unit=imported.get("unit"), method=imported["tool_name"], version=str(imported["tool_version"]), parameters=params,
                   limitations=["Imported from an external tool; OncoInterpret did not compute or validate this value."], details={"category": cat, "threshold": imported["threshold"], "provenance": "IMPORTED"})


def hrd_result() -> dict[str, Any]:
    return _result("HRD", BiomarkerStatus.NOT_AVAILABLE, method="n/a", version="n/a", reason="HRD module is planned and not implemented (requires genome-wide CNV/LOH or signature inputs and separate validation).")


def biomarker_results(sample: dict[str, Any], variants: list[dict[str, Any]], annotations: dict[str, Any], evidence: dict[str, Any], sources: list[dict[str, Any]],
                      annotation_available: bool, tmb_policy: dict[str, Any] | None, msi_import: dict[str, Any] | None) -> list[dict[str, Any]]:
    return [compute_tmb(sample, variants, annotations, evidence, sources, annotation_available, tmb_policy), msi_result(msi_import, sample.get("sample_code")), hrd_result()]
