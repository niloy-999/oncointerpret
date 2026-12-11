# Validation plan

*What is validated today is stated precisely; what is still required before scientific claims is listed as a plan, not as a result.*

## A. Already evidenced (executed)
| Claim | Evidence |
|---|---|
| Normalization yields the leftmost haplotype-equivalent representation | independent brute-force oracle, 1,500 random repeat-rich indels + 800 random substitutions; sabotaged implementation fails the oracle |
| Annotation matches design truth on a controlled genome | 24 variants (plus/minus strand, SNV/indel, splice, UTR, up/downstream) whose expected consequence/HGVS derive from codon-level construction, not from pipeline output |
| Build/reference mismatches are blocked | tests for REF mismatch, contig-length mismatch, GRCh37-header-vs-GRCh38-reference, declared-vs-reference build |
| TMB arithmetic and gating | hand-checkable demo (4 counted / 1.0 Mb = 4.0 mut/Mb; 2 germline-in-normal and 1 synonymous excluded) + unit tests for each NOT_COMPUTABLE reason |
| MSI is never inferred | tests: no import → `NOT_AVAILABLE`; malformed/QC-failed import rejected |
| Reproducibility & resumability | identical stage output checksums on re-run; resume reuses unchanged stages; changed input/config invalidates; injected failure then resume completes |
| Auth primitives | password hashing/verify, JWT forgery/`alg=none`/expiry, RBAC matrix, rate limit |

All of the above use **synthetic fixtures and design-derived truths**. They prove the *software behaves as specified*, **not** that results are scientifically valid on real data.

## B. Required before any scientific claim (not yet done)
1. **Normalization concordance** with `bcftools norm` and `vt normalize` on a real benchmark VCF (e.g. GIAB HG002 small-variant truth set, GRCh38): report % identical normalized keys; CI runs `scripts/bcftools_parity.py` on the synthetic set only.
2. **Annotation concordance** of the offline annotator *and* the VEP adapter against Ensembl VEP/ClinVar on ≥ 1,000 real variants (consequence term, HGVS c./p.); document disagreements by class. Pin VEP release and cache.
3. **Evidence retrieval accuracy:** random-sample 100 variants per source, confirm manually that matched records correspond to the variant (allele normalization, build) and that unmatched variants truly lack records.
4. **TMB benchmarking:** compare against an established calculator on a public cohort with a documented territory (and a published panel/exome TMB reference); characterise bias for tumour-only filtering.
5. **Prioritization audit:** on a labelled set (e.g. ClinVar P/LP vs B/LB, CIViC level A/B variants), report how the rule set ranks them; review false positives/negatives; calibrate or document thresholds.
6. **Performance & scale:** measure runtime/memory for exome-sized VCFs; the pure-Python index loaders load snapshots into memory (full ClinVar needs several GB; gnomAD must be region-restricted).
7. **Independent expert review** of the rule set, tier-hint mapping, limitations text and report wording.
8. **Security:** run `make test-api`, dependency scans, and an external review before any real-patient use (`docs/security-and-privacy.md`).

## C. Acceptance template (fill in on your data)
| Test | Dataset (id, version, checksum) | Metric | Threshold | Result | Date | Reviewer |
|---|---|---|---|---|---|---|
| Normalization concordance | | % identical keys | ≥ 99.9 % | *not run* | | |
| Consequence concordance (canonical tx) | | % identical most-severe term | pre-register | *not run* | | |
| HGVS concordance | | % identical c./p. | pre-register | *not run* | | |
| Evidence precision (sampled) | | % correct matches | ≥ 98 % | *not run* | | |
| TMB vs reference calculator | | mean abs. diff (mut/Mb) | pre-register | *not run* | | |

Pre-registering thresholds before looking at results avoids tuning to the test set. Store datasets by checksum (`docs/dataset-manifest-template.yaml`).
