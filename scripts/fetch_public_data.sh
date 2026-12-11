#!/usr/bin/env bash
# OPT-IN download of public reference data for REAL-DATA mode (see docs/real-data-mode.md).
# Large downloads (GRCh38 FASTA ~3 GB uncompressed, ClinVar ~100 MB) require explicit consent:  scripts/fetch_public_data.sh --yes
# NOT executed in the build sandbox (no network). URLs follow the official NCBI/Ensembl FTP layouts at the time of writing: verify before use.
# Terms: ClinVar (NCBI policies), Ensembl (open). gnomAD/CIViC/cBioPortal are NOT fetched here: follow their own download pages and terms.
set -euo pipefail
ENSEMBL_RELEASE="${ENSEMBL_RELEASE:-112}"
OUT="${OUT:-datasets/downloads}"
[ "${1:-}" = "--yes" ] || { echo "This downloads several GB. Re-run with --yes to proceed (OUT=$OUT, ENSEMBL_RELEASE=$ENSEMBL_RELEASE)."; exit 2; }
mkdir -p "$OUT"; cd "$OUT"
fetch() { echo "downloading $1"; curl -fSL --retry 3 -O "$1"; }
fetch "https://ftp.ensembl.org/pub/release-${ENSEMBL_RELEASE}/fasta/homo_sapiens/dna/Homo_sapiens.GRCh38.dna.primary_assembly.fa.gz"
fetch "https://ftp.ensembl.org/pub/release-${ENSEMBL_RELEASE}/gff3/homo_sapiens/Homo_sapiens.GRCh38.${ENSEMBL_RELEASE}.gff3.gz"
fetch "https://ftp.ncbi.nlm.nih.gov/pub/clinvar/vcf_GRCh38/clinvar.vcf.gz"
echo "decompressing FASTA (the built-in reader requires uncompressed FASTA)"; gunzip -kf Homo_sapiens.GRCh38.dna.primary_assembly.fa.gz
echo "recording checksums + retrieval date (copy into datasets/manifests/ using docs/dataset-manifest-template.yaml)"
{ echo "# retrieved: $(date -u +%Y-%m-%dT%H:%M:%SZ)"; sha256sum Homo_sapiens.GRCh38.dna.primary_assembly.fa Homo_sapiens.GRCh38.${ENSEMBL_RELEASE}.gff3.gz clinvar.vcf.gz; } | tee CHECKSUMS.txt
echo "done. Register these as reference datasets (docs/real-data-mode.md). NOTE: Ensembl contigs are named 1,2,... (no 'chr' prefix)."
