import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SYN = ROOT / "datasets" / "synthetic"
ASSEMBLY = "SYNTHETIC-MINI-1"


def expected():
    return json.loads((SYN / "expected.json").read_text())


def reference():
    from pipeline.adapters.reference import FastaReference
    return FastaReference(SYN / "reference" / "synthetic_mini.fa", ASSEMBLY)
