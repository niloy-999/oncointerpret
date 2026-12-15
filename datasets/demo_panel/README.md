# OncoInterpret demo panel (generated)

A **generated** compact genome (`ONCO-DEMO-PANEL-1`) with eight real cancer-gene symbols (TP53, KRAS, NRAS, BRAF, EGFR, PIK3CA, PTEN, IDH1), their real strands and protein lengths, and the
real hotspot codons (e.g. TP53 p.Arg175His, KRAS p.Gly12Cys, BRAF p.Val600Glu, EGFR p.Leu858Arg / p.Glu746_Ala750del / p.Thr790Met, PIK3CA p.His1047Arg, IDH1 p.Arg132His).

**What is real and what is not**
- Real: gene symbols, strands, protein lengths, hotspot protein changes, well-known drug associations used as the basis of the illustrative evidence.
- Generated: the DNA sequence, all coordinates (this is **not** GRCh38), exon layout, every VCF, and the cohort.
- Illustrative: the ClinVar-, gnomAD- and CIViC-format records were written from widely known public knowledge for software demonstration. They are **not** official releases
  (IDs are `DEMO-*`), frequencies are approximate, and nothing here has been validated. Verify against the live sources before any real use.
- No real patient data. Research use only; not for clinical decision-making.

## Samples (case code, sample, VCF column, reference build `ONCO-DEMO-PANEL-1`, callable bases)
| VCF | Case | Samples | Tumor type / DOID | Callable bases |
|---|---|---|---|---|
| `luad_0142_tumor_normal.vcf` | CASE-LUAD-0142 | LUAD-0142-T1, LUAD-0142-N | Lung adenocarcinoma / DOID:3910 | 1,200,000 |
| `luad_0142_relapse_tumor_only.vcf` | CASE-LUAD-0142 | LUAD-0142-T2 | Lung adenocarcinoma / DOID:3910 | 1,200,000 |
| `crc_0087_tumor_only.vcf` | CASE-CRC-0087 | CRC-0087-T | Colorectal cancer / DOID:9256 | 1,000,000 |
| `melanoma_0031_tumor_only.vcf` | CASE-MEL-0031 | MEL-0031-T | Melanoma / DOID:1909 | 1,000,000 |
| `glioma_0019_tumor_only.vcf` | CASE-GLI-0019 | GLI-0019-T | Glioma / DOID:3070 | 1,000,000 |

Register the files in the app under reference build `ONCO-DEMO-PANEL-1`. Regenerate everything with `python scripts/make_demo_panel.py`.
