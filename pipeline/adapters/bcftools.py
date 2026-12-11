"""bcftools wrapper used as an INDEPENDENT cross-check of the built-in normalizer.

Security: subprocess with argument arrays only (never a shell); all paths are server-controlled.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from pipeline.adapters.vcf import read_vcf
from pipeline.schemas.models import PipelineError


class ToolUnavailable(PipelineError):
    code = "TOOL_UNAVAILABLE"


def find_bcftools(cmd: str = "bcftools") -> str | None:
    return shutil.which(cmd)


def bcftools_version(cmd: str = "bcftools") -> str:
    exe = find_bcftools(cmd)
    if not exe:
        raise ToolUnavailable("bcftools not found on PATH")
    out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=30, check=True).stdout
    m = re.search(r"bcftools\s+([0-9][\w.\-]*)", out)
    return m.group(1) if m else out.splitlines()[0]


def build_norm_command(exe: str, vcf: str, fasta: str, out: str) -> list[str]:
    # -m -any: split multiallelics; -c e: error on REF mismatch; -f: reference for left-alignment
    return [exe, "norm", "-f", fasta, "-m", "-any", "-c", "e", "-O", "v", "-o", out, vcf]


def bcftools_normalized_keys(vcf: str | Path, fasta: str | Path, assembly: str, cmd: str = "bcftools", timeout: int = 600) -> set[str]:
    exe = find_bcftools(cmd)
    if not exe:
        raise ToolUnavailable("bcftools not found on PATH")
    with tempfile.TemporaryDirectory() as td:
        out = str(Path(td) / "norm.vcf")
        proc = subprocess.run(build_norm_command(exe, str(vcf), str(fasta), out), capture_output=True, text=True, timeout=timeout)
        if proc.returncode != 0:
            raise PipelineError("bcftools norm failed", code="BCFTOOLS_FAILED", details={"stderr_tail": proc.stderr[-500:]})
        _h, recs = read_vcf(out)
        keys = set()
        for r in recs:
            for a in r.alts:
                if re.fullmatch(r"[ACGT]+", a):
                    keys.add(f"{assembly}:{r.chrom}:{r.pos}:{r.ref}:{a}")
        return keys


def compare_key_sets(python_keys: set[str], other_keys: set[str]) -> dict[str, Any]:
    return {"n_python": len(python_keys), "n_bcftools": len(other_keys), "only_python": sorted(python_keys - other_keys)[:50], "only_bcftools": sorted(other_keys - python_keys)[:50], "concordant": python_keys == other_keys}
