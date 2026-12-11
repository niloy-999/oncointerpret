# Real-data mode (bring your own data)

> The build environment had **no network and no VEP/bcftools/Docker**, so this path was **not executed by the authors**. The adapters are unit-tested against format fixtures; plan a validation pass (`docs/validation-plan.md`) before trusting results. Use only data you are permitted to process, de-identified, in a secured environment.

1. **Reference + gene model.** Download an uncompressed FASTA and GFF3 for the *same* assembly and release (e.g. `scripts/fetch_public_data.sh --yes`, ~3 GB). Ensembl contigs are `1,2,…` while many VCFs use `chr1`: the validator maps the `chr` prefix with a recorded warning; other mismatches are errors.
2. **Evidence snapshots** (subset to your panel/exome regions if large — loaders index in memory): ClinVar VCF (GRCh38), a gnomAD sites VCF restricted to your regions with `AF` fields (set `coverage: "full"` only if it truly covers the genome/exome), CIViC interchange TSVs (see `pipeline/adapters/evidence.py` for the required columns; adapting a CIViC nightly dump is a manual step and unverified), optional cBioPortal-format study folder.
3. **Register datasets** (after `make up`):
   ```bash
   docker compose exec api python -m app.datasets_cli add --kind REFERENCE_GENOME --name GRCh38-ensembl112 --assembly GRCh38 --version ensembl-112 \
       --config '{"fasta": "/app/data/ref/Homo_sapiens.GRCh38.dna.primary_assembly.fa"}'
   docker compose exec api python -m app.datasets_cli add --kind GENE_MODEL --name ensembl112-gff3 --assembly GRCh38 --version ensembl-112 --config '{"gff3": "/app/data/ref/Homo_sapiens.GRCh38.112.gff3"}'
   docker compose exec api python -m app.datasets_cli add --kind EVIDENCE_SNAPSHOT --name clinvar-2026-01 --assembly GRCh38 --version 2026-01 \
       --config '{"provider": "clinvar", "path": "/app/data/ref/clinvar.vcf", "release_version": "2026-01", "retrieved_at": "2026-01-05T00:00:00+00:00", "coverage": "full"}'
   ```
   (Mount your files into the `appdata` volume or add a bind mount to the `api`/`worker` services.) Remove `--demo` seeding by setting `ONCO_SEED_ARGS=` and `ONCO_SYNTHETIC_MODE=false` in `.env`.
4. **Samples:** declare `reference_build` exactly as the dataset `assembly` (e.g. `GRCh38`) and the VCF column names; give `callable_bases` (assay-defined territory) if you want TMB.
5. **VEP (recommended for real data):** install a pinned Ensembl VEP + cache, set a profile with `"annotation": {"engine": "vep", "cache_dir": "...", "cache_version": "112"}`. The adapter's command is built as an argument list; the run records the VEP version/cache from the output header.
6. **Never** mix assemblies: a snapshot of another assembly is reported `ASSEMBLY_MISMATCH` and ignored.
