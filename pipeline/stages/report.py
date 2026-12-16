"""Report assembly and export (JSON, CSV, TSV, HTML, PDF). Every artefact carries the research-use notice and provenance."""
from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from pipeline import PIPELINE_VERSION, RESEARCH_USE_NOTICE
from pipeline.utils import sha256_file, utcnow_iso

LIMITATIONS = [
    "Research use only. This output is not a diagnosis and must not be used for patient-care decisions.",
    "Candidate prioritization is automated and rule-based; it is distinct from expert-reviewed interpretation.",
    "Tier hints are a simplified heuristic informed by AMP/ASCO/CAP concepts; no guideline compliance is claimed.",
    "Evidence is limited to the locally configured source snapshots listed in section 9; absence of evidence is not evidence of absence.",
    "Only SNVs and small indels are processed. CNVs, structural variants and fusions are not detected by this pipeline.",
    "TMB is reported only when a callable territory and inclusion policy are defined; MSI is never inferred from a small-variant VCF.",
    "Gene-drug entries are research information from curated sources, not treatment recommendations.",
    "ClinVar classifications describe the pathogenicity of germline variants (with some somatic submissions); they are not somatic oncogenicity or therapeutic classifications.",
]
CSV_COLUMNS = ["gene_symbol", "variant_key", "hgvs_c", "hgvs_p", "consequence", "impact", "variant_class", "vaf", "depth", "alt_depth", "filter_status", "filter_reasons",
               "clinvar", "gnomad_af", "evidence_count", "candidate_level", "points", "tier_hint", "review_status", "transcript_id"]


def variant_rows(result: dict[str, Any]) -> list[dict[str, Any]]:
    return result["variants"]


def build_report(result: dict[str, Any], reviews: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    rows = variant_rows(result)
    ev_rows = []
    for v in rows:
        for e in v["evidence"]:
            ev_rows.append({"variant": v["hgvs_c"] or v["key"], **{k: e.get(k) for k in ("source", "source_record_id", "evidence_category", "evidence_level", "disease_context", "assertion", "source_release", "retrieved_at")}})
    return {
        "notice": RESEARCH_USE_NOTICE, "generated_at": utcnow_iso(), "run_id": result["run_id"], "pipeline_version": PIPELINE_VERSION, "rule_set_version": result["rule_set_version"],
        "sample": result["sample"], "reference": result["reference"], "input": result["input"], "stages": [s for s in result["stages"] if s["name"] != "REPORTING"], "summary": result["summary"],
        "biomarkers": result["biomarkers"], "variants": rows, "evidence_rows": ev_rows, "gene_drug": result["gene_drug"], "reviews": reviews or [], "sources": result["sources"],
        "limitations": LIMITATIONS, "synthetic": any(s.get("synthetic") for s in result["sources"]), "config_snapshot_sha256": result["config_snapshot_sha256"],
    }


def _csv(rows: list[dict[str, Any]], delim: str) -> str:
    buf = io.StringIO()
    buf.write(f"# {RESEARCH_USE_NOTICE}\n")
    w = csv.writer(buf, delimiter=delim, lineterminator="\n")
    w.writerow(CSV_COLUMNS)
    for v in rows:
        v = {**v, "variant_key": v.get("variant_key") or v.get("key")}  # the result stores the normalized variant key under "key"
        w.writerow([";".join(v[c]) if isinstance(v.get(c), list) else ("" if v.get(c) is None else v.get(c)) for c in CSV_COLUMNS])
    return buf.getvalue()


_PDF_MAP = {"\u2265": ">=", "\u2264": "<=", "\u2192": "->", "\u2014": "-", "\u2013": "-", "\u2022": "*", "\u00b7": "|", "\u2019": "'", "\u201c": '"', "\u201d": '"'}


_HUMAN = {"SENSITIVITYRESPONSE": "Sensitivity / response", "FILTERED_TECHNICAL": "Filtered (technical)", "CANDIDATE_HIGH": "Candidate (high)", "NOT_ASSESSED": "Not assessed",
          "ONCOGENICITY": "Oncogenicity", "PENDING_REVIEW": "Pending review"}


def human(v: Any) -> Any:
    """Readable label for an enum-style value (PENDING_REVIEW -> Pending review, SENSITIVITYRESPONSE -> Sensitivity / response). JSON and CSV keep the raw values."""
    if v is None or v == "":
        return v
    t = str(v)
    if t in _HUMAN:
        return _HUMAN[t]
    if len(t) > 3 and t == t.upper() and re.fullmatch(r"[A-Z0-9_]+", t):
        return t.replace("_", " ").lower().capitalize()
    return t


def human_consequence(v: Any) -> str:
    return str(v).replace("_", " ").replace("&", ", ") if v else "-"


def human_filter(v: dict[str, Any]) -> str:
    reasons = v.get("filter_reasons") or []
    if not reasons:
        return str(human(v["filter_status"]))
    return "Filtered: " + ", ".join(re.sub(r"\bvaf\b", "VAF", re.sub(r"[_:]", " ", r).lower()) for r in reasons)


def assay_label(smp: dict[str, Any]) -> str:
    a, p = smp.get("assay_type"), smp.get("panel_name")
    return f"{a or 'not specified'} / {p}" if p else (a or "Not specified")


def short_list(v: Any, n: int = 3) -> str:
    """Long semicolon-separated condition lists (ClinVar can list a dozen) are shortened for the printed report; the full text stays in JSON."""
    if not v:
        return "-"
    parts = [x.strip() for x in str(v).split(";") if x.strip()]
    return "; ".join(parts[:n]) + (f" (+{len(parts) - n} more)" if len(parts) > n else "")


def day(v: Any) -> str:
    return str(v)[:10] if v else "-"


def pdf_safe(s: Any) -> str:
    """ReportLab's built-in fonts lack many glyphs (they render as black boxes): map or replace them."""
    t = "" if s is None else str(s)
    for k, v in _PDF_MAP.items():
        t = t.replace(k, v)
    return t.encode("cp1252", "replace").decode("cp1252")


def write_pdf(rep: dict[str, Any], path: Path) -> None:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Table, TableStyle

    ss = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=8.5, leading=11)
    small = ParagraphStyle("s", parent=body, fontSize=7, leading=9)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=11, spaceBefore=10, spaceAfter=4)
    P = lambda t, st=body: Paragraph(escape(pdf_safe(t)), st)  # noqa: E731

    def tbl(data: list[list[Any]], widths: list[float] | None = None) -> Table:
        t = Table([[P(c, small) for c in row] for row in data], colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e5e7eb")), ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#9ca3af")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        return t

    def footer(c, d):  # noqa: ANN001
        c.saveState()
        c.setFont("Helvetica", 7)
        c.drawString(12 * mm, 7 * mm, pdf_safe(f"{rep['notice']}  |  run {rep['run_id']}  |  page {d.page}"))
        c.restoreState()

    doc = SimpleDocTemplate(str(path), pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm, bottomMargin=14 * mm, title="OncoInterpret research report", author="OncoInterpret")
    s = rep["sample"]
    el: list[Any] = [P("OncoInterpret research report", ss["Title"]), P(rep["notice"], ParagraphStyle("n", parent=body, textColor=colors.HexColor("#92400e"), fontSize=10))]
    if rep["synthetic"]:
        el.append(P("SYNTHETIC DEMONSTRATION DATA: all genes, evidence and cohort records are fictional test fixtures.", ParagraphStyle("sy", parent=body, textColor=colors.HexColor("#5b21b6"))))
    el += [P(f"Run {rep['run_id']} | generated {rep['generated_at']} | pipeline {rep['pipeline_version']} | rule set {rep['rule_set_version']}"), P("1. Sample and assay", h2),
           tbl([["Sample", "Type", "Assay / panel", "Reference build", "Callable bases", "Tumor type (context)", "Input sha256"],
                [s["sample_code"], s["sample_type"], assay_label(s), rep["reference"]["build"], s.get("callable_bases") or "not defined", s.get("tumor_type") or "n/a", rep["input"]["sha256"]]]),
           P("2. Provenance", h2), tbl([["Stage", "Status", "Tool", "Version", "Started", "Finished"]] + [[human(x["name"]), human(x["status"]), x["tool"], x["tool_version"], x["started_at"], x["finished_at"]] for x in rep["stages"]]),
           P("3. QC summary", h2), P(f"{rep['summary']['n_variants']} variants: {rep['summary']['by_filter_status'].get('PASS', 0)} passed technical filters, {rep['summary']['by_filter_status'].get('FILTERED', 0)} filtered (retained and listed). Skipped non-small-variant alleles: {rep['summary']['n_skipped']}."),
           P("4. Biomarkers", h2)]
    el.append(tbl([["Biomarker", "Status", "Value", "Method", "Reason / limitations"]] + [[b["biomarker_type"], human(b["status"]), (f"{b['value']:.2f} {b['unit'] or ''}" if b["value"] is not None else "-"), f"{b['method']} {b['method_version']}", " | ".join(filter(None, [b.get("reason")] + b.get("limitations", [])))] for b in rep["biomarkers"]], [25 * mm, 28 * mm, 25 * mm, 45 * mm, 150 * mm]))
    el += [PageBreak(), P("5. Variants (automated candidate prioritization - not expert-reviewed)", h2)]
    el.append(tbl([["Gene", "Variant", "Consequence", "VAF", "Depth", "ClinVar", "gnomAD AF", "Level", "Tier hint", "Filter", "Review"]] + [
        [v["gene_symbol"] or "-", (v["hgvs_c"] or v["key"]) + (f" ({v['hgvs_p']})" if v["hgvs_p"] else ""), human_consequence(v["consequence"]), f"{v['vaf']:.2f}" if v["vaf"] is not None else "-", v["depth"] if v["depth"] is not None else "-",
         v["clinvar"] or "-", f"{v['gnomad_af']:.3g}" if v["gnomad_af"] is not None else "-", human(v["candidate_level"]), v["tier_hint"] or "-", human_filter(v), human(v["review_status"])] for v in rep["variants"]],
        [18 * mm, 48 * mm, 38 * mm, 11 * mm, 11 * mm, 28 * mm, 16 * mm, 30 * mm, 14 * mm, 36 * mm, 24 * mm]))
    el += [P("6. Evidence (source records)", h2), tbl([["Variant", "Source", "Record", "Category", "Level", "Disease", "Assertion", "Release", "Retrieved"]] + [[e["variant"], e["source"], e["source_record_id"], human(e["evidence_category"]), e["evidence_level"] or "-", short_list(e["disease_context"]), human(e["assertion"]) or "-", e["source_release"], day(e["retrieved_at"])] for e in rep["evidence_rows"]],
                [24 * mm, 16 * mm, 44 * mm, 34 * mm, 13 * mm, 38 * mm, 34 * mm, 35 * mm, 22 * mm]),
           P("7. Gene-drug evidence (research information; not a treatment recommendation)", h2)]
    el.append(tbl([["Gene", "Alteration", "Therapy (as recorded)", "Disease", "Level", "Direction", "Source"]] + [[g["gene_symbol"], g["alteration"] or "-", g["therapy"], g["disease_context"], g["evidence_level"], f"{human(g['direction'])}: {human(g['significance'])}", f"{g['source']} {g['source_record_id']}"] for g in rep["gene_drug"]]) if rep["gene_drug"] else P("None found in available sources."))
    el.append(P("8. Reviewer notes", h2))
    el.append(tbl([["Variant", "Status", "Tier/class", "Rationale", "Reviewer", "When"]] + [[x["variant"], human(x["review_status"]), f"{x.get('tier') or ''} {x.get('classification') or ''}", x["rationale"], x["reviewed_by"], x["reviewed_at"]] for x in rep["reviews"]]) if rep["reviews"] else P("No reviewer decisions recorded. All interpretations are automated."))
    el += [P("9. Data sources", h2), tbl([["Source", "Status", "Release", "Retrieved", "Assembly", "Coverage", "Note"]] + [[x["name"], human(x["status"]), x.get("release_version") or "-", day(x.get("retrieved_at")), x.get("assembly") or "-", x.get("coverage") or "-", x.get("reason") or ""] for x in rep["sources"]],
                [34 * mm, 28 * mm, 32 * mm, 22 * mm, 40 * mm, 18 * mm, 99 * mm]),
           P("10. Limitations", h2)] + [P("* " + l) for l in rep["limitations"]]
    doc.build(el, onFirstPage=footer, onLaterPages=footer)


def write_reports(result: dict[str, Any], out_dir: Path, reviews: list[dict[str, Any]] | None = None, formats: tuple[str, ...] = ("json", "csv", "tsv", "html", "pdf")) -> list[dict[str, Any]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    rep = build_report(result, reviews)
    files: list[dict[str, Any]] = []

    def emit(fmt: str, name: str, data: str | bytes | None = None, writer=None) -> None:  # noqa: ANN001
        p = out_dir / name
        if writer:
            writer(p)
        else:
            p.write_text(data, encoding="utf-8") if isinstance(data, str) else p.write_bytes(data or b"")
        files.append({"format": fmt, "filename": name, "sha256": sha256_file(p), "size_bytes": p.stat().st_size})

    if "json" in formats:
        emit("json", "report.json", json.dumps(rep, indent=1, sort_keys=True, default=str))
    if "csv" in formats:
        emit("csv", "variants.csv", _csv(rep["variants"], ","))
    if "tsv" in formats:
        emit("tsv", "variants.tsv", _csv(rep["variants"], "\t"))
    if "html" in formats:
        from jinja2 import Environment, FileSystemLoader, select_autoescape
        env = Environment(loader=FileSystemLoader(str(Path(__file__).resolve().parents[2] / "reports" / "templates")), autoescape=select_autoescape(["html", "j2"]))
        env.filters.update(short=short_list, human=human, hcons=human_consequence, hfilter=human_filter, assay=assay_label)
        emit("html", "report.html", env.get_template("report.html.j2").render(r=rep))
    if "pdf" in formats:
        emit("pdf", "report.pdf", writer=lambda p: write_pdf(rep, p))
    return files
