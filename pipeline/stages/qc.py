"""Technical (assay/caller-level) filters. Deliberately separate from biological/clinical evidence.

Filtered variants are never discarded: they are stored with machine-readable reasons.
"""
from __future__ import annotations

from typing import Any

from pipeline.schemas.models import FilterStatus

DEFAULT_QC = {
    "min_depth": 10,
    "min_alt_depth": 3,
    "min_vaf": 0.05,
    "min_qual": None,
    "accepted_caller_filters": ["PASS"],
    "normal_vaf_germline_flag": 0.10,  # alt VAF in matched normal at/above this flags probable germline
    "normal_min_depth": 8,
}


def evaluate_technical_filters(rec_filters: list[str], qual: float | None, metrics: dict[str, Any], carries_alt: bool | None, cfg: dict[str, Any]) -> tuple[str, list[str], list[str]]:
    """Return (filter_status, reasons, qc_notes). Missing metrics are noted, not invented."""
    reasons: list[str] = []
    notes: list[str] = []
    accepted = set(cfg.get("accepted_caller_filters", ["PASS"]))
    if not rec_filters:
        notes.append("FILTER_NOT_APPLIED_BY_CALLER")
    else:
        bad = [f for f in rec_filters if f not in accepted]
        if bad:
            reasons += [f"CALLER_FILTER:{f}" for f in bad]
    if metrics.get("no_call"):
        reasons.append("NO_CALL")
    elif carries_alt is False:
        reasons.append("ALT_NOT_CARRIED_IN_SAMPLE")
    depth, alt_d, vaf = metrics.get("depth"), metrics.get("alt_depth"), metrics.get("vaf")
    if depth is None:
        notes.append("DEPTH_NOT_REPORTED")
    elif depth < cfg["min_depth"]:
        reasons.append("LOW_DEPTH")
    if alt_d is None:
        notes.append("ALT_DEPTH_NOT_REPORTED")
    elif alt_d < cfg["min_alt_depth"]:
        reasons.append("LOW_ALT_DEPTH")
    if vaf is None:
        notes.append("VAF_NOT_REPORTED")
    elif vaf < cfg["min_vaf"]:
        reasons.append("LOW_VAF")
    mq = cfg.get("min_qual")
    if mq is not None and qual is not None and qual < mq:
        reasons.append("LOW_QUAL")
    return (FilterStatus.FILTERED if reasons else FilterStatus.PASS).value, reasons, notes
