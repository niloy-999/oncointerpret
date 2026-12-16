# Real-data test case (public TCGA tumor/normal on the real GRCh38 genome)

`scripts/real_case.py` builds a small, real-life test: **one TCGA tumor/normal case** (open-access somatic mutations from the GDC) analysed against the **real GRCh38 reference**, the real **Ensembl** gene model and real **ClinVar**, restricted to a panel of ~75 cancer genes (like a targeted panel).

Run it from the project folder with your virtual environment active (needs Python 3.11+, `curl`, ~4 GB free disk and a good connection for the first run):

```bash
python scripts/real_case.py fetch --project TCGA-SKCM
python scripts/real_case.py prepare
python scripts/real_case.py run
```

| Step | What happens | Time |
|---|---|---|
| `fetch` | Downloads Ensembl 112 GRCh38 FASTA + GFF3, ClinVar GRCh38 VCF and up to 25 open-access TCGA MAF files into `datasets/real/` (ignored by git) | 10–40 min |
| `prepare` | Panel gene model, panel-only ClinVar, picks the MAF with a well-known hotspot, converts it to a VCF with tumor + normal columns, computes the panel's coding territory | 3–10 min (first time indexes the FASTA) |
| `run` | Runs the pipeline and writes `real_case_output/` (report.html, report.pdf, variants.csv, report.json) | under 1 min |

Other projects: `--project TCGA-LUAD`, `TCGA-COAD`, `TCGA-BRCA`, `TCGA-LGG`, `TCGA-STAD`.

## What is real
Patient-derived somatic calls (TCGA, de-identified, open access: cite TCGA/GDC), the GRCh38 reference, Ensembl 112 transcripts, ClinVar. Read counts in the VCF come from the MAF's tumor/normal counts.

## What this test does *not* contain
- **No gnomAD, CIViC, COSMIC or OncoKB.** Evidence is ClinVar only, so well-known hotspots such as BRAF V600E reach "Candidate", not "Candidate (high)": the rules require therapeutic evidence for the top level.
- The input is an exome MAF restricted to panel genes, not a raw panel VCF; the TMB denominator is the panel's coding territory (about 0.3 Mb), so TMB is only a rough research number.
- Annotation uses the built-in gene-model annotator, not Ensembl VEP.

## Verification status
The conversion, panel subsetting, contig-name handling (GDC `chr7` vs Ensembl `7`) and pipeline run are tested on look-alike fixtures (`pipeline/tests/test_real_case.py`). **The live downloads and the first run on the full real genome have not been executed by the authors.** If a step fails, keep the error message: it is exactly the information needed to fix it.

## How to read the result
1. `report.html`/`report.pdf`: look at section 5 (variants) for the candidates, section 4 for TMB.
2. Compare with the MAF: genes, protein changes (`HGVSp_Short`) and read counts should agree with the pipeline's output for the same positions.
3. Check ClinVar claims on the NCBI ClinVar website for a few variants.
4. Remember this is research software: nothing here is a clinical interpretation.
