#!/usr/bin/env python3
"""Cross-check the built-in normalizer against bcftools norm on the synthetic VCFs. Exits non-zero on any discordance.
Requires bcftools on PATH. (Not executable in the offline build sandbox; runs in CI where bcftools is installed.)"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline.adapters.bcftools import bcftools_normalized_keys, bcftools_version, compare_key_sets  # noqa: E402
from pipeline.adapters.reference import FastaReference  # noqa: E402
from pipeline.stages.normalize import normalize_vcf  # noqa: E402

SYN = ROOT / "datasets" / "synthetic"
ref = FastaReference(SYN / "reference" / "synthetic_mini.fa", "SYNTHETIC-MINI-1")
print("bcftools", bcftools_version())
bad = 0
for vcf, sample in [("tumor_only_001.vcf", "SAMPLE-TUMOR-001"), ("tumor_normal_002.vcf", "SAMPLE-TUMOR-002")]:
    mine = {v["key"] for v in normalize_vcf(str(SYN / "vcf" / vcf), ref, vcf_sample_name=sample)["variants"]}
    theirs = bcftools_normalized_keys(SYN / "vcf" / vcf, SYN / "reference" / "synthetic_mini.fa", ref.build)
    r = compare_key_sets(mine, theirs)
    print(f"{vcf}: python={r['n_python']} bcftools={r['n_bcftools']} concordant={r['concordant']}")
    if not r["concordant"]:
        bad += 1
        print("  only built-in:", r["only_python"][:10], "\n  only bcftools:", r["only_bcftools"][:10])
sys.exit(1 if bad else 0)
