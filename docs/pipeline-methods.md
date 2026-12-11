# Pipeline methods, thresholds and limitations

*Research use only. This document describes what the code does today; it is not a validation claim.*

## 1. VCF validation (`pipeline/adapters/vcf.py`)

Input is read by **content** (gzip magic bytes), never by file name. Findings are structured `{code, severity, message, line}`; ERROR blocks the run, WARNING does not.

| Code | Severity | Meaning |
|---|---|---|
| `E_EMPTY_FILE`, `E_CORRUPT_FILE` | ERROR | empty / truncated or unreadable (gzip/UTF-8) |
| `E_NO_FILEFORMAT`, `E_UNSUPPORTED_VERSION`, `E_NO_COLUMN_LINE`, `E_BAD_COLUMNS` | ERROR | not a VCF 4.0–4.5 or malformed header |
| `E_MALFORMED_RECORD`, `E_BAD_POS`, `E_BAD_REF`, `E_BAD_ALT`, `E_BAD_QUAL`, `E_SAMPLE_COLUMN_COUNT` | ERROR | malformed record (line number reported) |
| `E_SAMPLE_AMBIGUOUS`, `E_SAMPLE_NOT_FOUND`, `E_NORMAL_SAMPLE_NOT_FOUND` | ERROR | multi-sample VCF without an explicit column mapping |
| `E_BUILD_DECLARED_MISMATCH` | ERROR | sample declares a different build than the selected reference |
| `E_BUILD_MISMATCH` | ERROR | VCF `##contig` lengths match a *different* known human build (GRCh37 vs GRCh38) than the reference |
| `E_CONTIG_LENGTH_MISMATCH` | ERROR | header contig length differs from the reference FASTA |
| `E_UNKNOWN_CONTIG`, `E_POS_OUT_OF_RANGE` | ERROR | contig absent from reference / position beyond contig end |
| `E_REF_MISMATCH` | ERROR | REF allele ≠ reference base(s) at that position (wrong build, edited file) |
| `E_ALT_EQUALS_REF` | ERROR | ALT identical to REF |
| `W_UNSUPPORTED_ALLELE` | WARNING | symbolic/breakend/`*` ALT: **recorded and skipped, never silently dropped** |
| `W_NO_CONTIG_LINES`, `W_NO_SAMPLE_COLUMNS`, `W_NO_RECORDS`, `W_REFERENCE_HEADER_CONFLICT`, `W_CONTIG_NAME_ALIASED` | WARNING | build cannot be confirmed from header / no genotype columns / empty / `##reference` text disagrees / `chr` prefix mapped (recorded in provenance) |

Build signature table: chr1–22, X, Y lengths of GRCh37 and GRCh38 (transcribed from the assembly reports; cross-check against your own `.fai`, see `docs/validation-plan.md`). A declared build is never overridden.

**Per-sample metrics** (never invented): VAF = `AD[alt] / sum(AD)` if `AD` present, else FORMAT `AF[alt]`, else *not reported*. Depth = FORMAT `DP`, else `sum(AD)`. `GT` determines whether the alt allele is carried (multiallelic `0/1/2` handled).

## 2. Normalization (`pipeline/stages/normalize.py`)

Trim/left-align per Tan, Abecasis & Kang (Bioinformatics 2015): (1) trim the common suffix; (2) if an allele became empty, extend one base left from the reference and repeat; (3) trim the common prefix while both alleles keep ≥ 2 bases. Multiallelic records are split per ALT. Identity key: `<assembly>:<contig>:<pos>:<ref>:<alt>`.
*Evidence:* tested against an independent brute-force oracle (leftmost haplotype-equivalent representation) on 1,500 random repeats-rich indels and 800 random substitutions; a deliberately sabotaged normalizer fails the oracle (mutation check). Optionally cross-checked against `bcftools norm` (`profile.normalizer = "bcftools"` or `scripts/bcftools_parity.py`): discordance **fails the run**.
Duplicate normalized keys keep the first record and note `DUPLICATE_RECORD_IGNORED`.

## 3. Technical QC (`pipeline/stages/qc.py`) — separate from biology

Defaults (profile-configurable): caller FILTER must be `PASS` (a `.` FILTER is noted `FILTER_NOT_APPLIED_BY_CALLER`); depth ≥ 10; alt reads ≥ 3; VAF ≥ 0.05; optional QUAL; no-call genotype and "alt not carried" are filtered. Missing metrics are noted (`DEPTH_NOT_REPORTED`, …), not failed. Matched-normal: alt detected when normal VAF ≥ 0.10 at depth ≥ 8 (flag only; used by TMB). These are **policy defaults, not validated assay thresholds**.

## 4. Annotation (`pipeline/stages/annotate.py`)

* **`GeneModelAnnotator`** (offline *reference implementation*; used for the synthetic demo and tests; usable with a GFF3 + FASTA pair). Applies the variant to the transcript CDS and re-translates, giving consequence, HGVS c./p. (SNV/MNV/indel in a single CDS segment, 3′ rule for c. indels incl. `dup`), UTR/intron/splice (donor/acceptor ±2, region 3 bp exon / 8 bp intron), up/downstream (5 kb). *Verified against 24 variants whose truth is derived from codon-level design* (plus-/minus-strand, in-frame deletion, frameshift, stop gained, synonymous, splice, UTR).
  **Not supported:** indel HGVS outside CDS, variants spanning exon/intron boundaries (reported as `coding_sequence_variant` + note), NMD, non-coding RNA transcripts, regulatory features, protein HGVS for frameshift uses the short `fsTer<n>` form only when a stop is reached in the CDS. **It is not a VEP replacement for real data.**
* **`VepAnnotator`**: builds an argument-list command for a pinned `vep --offline --vcf …`, writes a sites-only VCF keyed by variant key, parses `CSQ` using the field order from the header, captures VEP version/cache from `##VEP`. Parser verified on a *format fixture hand-written to the documented layout (not real VEP output)*; **execution against a real VEP install was not possible in the build environment.**

## 5. Evidence (`pipeline/adapters/evidence.py`, `cohort.py`)

Local snapshots only (no scraping). Matching is on the normalized key and **same assembly only**: a source of another assembly reports `ASSEMBLY_MISMATCH` and is not used. Snapshot alleles are re-normalized against the reference when loaded.

| Source | Reads | Notes |
|---|---|---|
| ClinVar | ClinVar-format VCF (`CLNSIG`, `CLNREVSTAT`, `CLNDN`, `ALLELEID`) | review status → 0–4 stars per ClinVar's published mapping; germline classification, shown as such |
| gnomAD | VCF with configurable INFO fields (`AF`, `AC`, `AN`, `nhomalt`, `AF_grpmax`) | `coverage: subset|full` — **absence from a subset is never interpreted as rarity** |
| CIViC | two interchange TSVs (variants with coordinates + evidence) | only `accepted` evidence; header-validated with a `column_map` override. *Adapting real CIViC nightly dumps is documented but unverified.* |
| COSMIC, OncoKB | — | `LICENSE_REQUIRED`: never queried, never imitated |
| Cohort | cBioPortal-format study folder (`data_mutations.txt`, `cases_sequenced.txt`) | gene-level and exact protein-change frequency with **denominator shown**; build/transcript differences not reconciled |

Staleness: snapshots older than `stale_after_days` (default 180) report `STALE` (still used, flagged).

## 6. Biomarkers (`pipeline/stages/biomarkers.py`)

**TMB** = counted variants ÷ (`callable_bases` / 10⁶), reported in mutations/Mb. Counted: PASS variants whose canonical-transcript consequence is protein-altering (missense, nonsense, frameshift, in-frame indels, start/stop loss, splice donor/acceptor); synonymous excluded; indels included by default. Germline handling is explicit (`auto` | `matched_normal` | `population_db` | both | `none_acknowledged`): matched normal excludes variants with alt detected in the normal; population filter excludes gnomAD AF > 0.001 (configurable).
`NOT_COMPUTABLE` (with reason) when: not a tumor sample; no/invalid `callable_bases`; no annotation; no germline-filter input (unless `none_acknowledged`, which adds an "overestimated" limitation); policy requires a normal/gnomAD that is absent. Limitations (user-declared territory, subset snapshot caveat, low counts) are attached to every result. **No High/Low label is assigned**; an optional configured reference threshold is reported descriptively ("below/at-or-above … assay-dependent").
**MSI** is `NOT_AVAILABLE` unless a validated external result is imported (tool, version, input type, score, threshold, category, QC). It is never inferred from a VCF. **HRD** is `NOT_AVAILABLE` (not implemented).

## 7. Prioritization (`pipeline/stages/prioritize.py`, `oncointerpret-rules-1.0.0`)

Automated *candidate prioritization*: ordering aid, not a classification. Points: consequence impact (HIGH 3, MODERATE 2), ClinVar P/LP +2 (conflicting +1), curated evidence (CIViC supports, tumor samples only) level A/B/C/D/E = 4/3/2/1/0 (+1 if disease context matches the sample), gene-list +1, absent from a *full* population snapshot +1. Levels: `CANDIDATE_HIGH` ≥ 6, `CANDIDATE` ≥ 3, `INSUFFICIENT_EVIDENCE` (potentially protein-altering but < 3), `LOW_PRIORITY` (also forced for common AF > 0.05 or ClinVar benign-like), `NOT_ASSESSED` (no annotation), `FILTERED_TECHNICAL`. Every rule that fired is listed with its points. Thresholds are heuristics chosen for transparency, **not validated**.
**Tier hints** (`I/II/III/IV-hint`, tumor only) are a simplified heuristic *informed by* AMP/ASCO/CAP tier concepts (e.g. I-hint = supporting predictive level A/B in the same disease context). They are **not** tier assignments and no guideline compliance is claimed. Reviewer-assigned tier/classification is stored separately (`review_decisions`).

## 8. Reproducibility

Deterministic JSON (sorted keys) → SHA-256 for stage outputs and config snapshots; paths are reduced to file names with file checksums recorded (no server paths in stored snapshots). Same input + config + pipeline version ⇒ identical stage output checksums (tested). The synthetic dataset is regenerated byte-identically from a seed (gzip mtime fixed).

## 9. Known limitations (summary)

Small variants only (SNV/indel); CNV/fusion **import adapters exist but are not wired into the pipeline/UI**; SVs unsupported. No HRD. Offline annotator is a reference implementation. Evidence is as current as your snapshots. Thresholds are defaults, not validated clinical cut-offs. Not for patient care.
