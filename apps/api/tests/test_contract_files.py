"""Static contract checks that need no server: demo JSON must cover every field the TypeScript types declare as required."""
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
TYPES = (REPO / "apps" / "web" / "lib" / "types.ts").read_text()
DEMO = REPO / "apps" / "web" / "public" / "demo-data"


def interface_fields(name: str) -> list[str]:
    """Top-level field names of a TypeScript interface (brace-aware; nested object types are skipped)."""
    m = re.search(r"export interface " + name + r"(?: extends \w+)? \{", TYPES)
    assert m, name
    depth, top, i = 1, [], m.end()
    while depth:
        ch = TYPES[i]
        depth += ch in "{(<[" and 1 or (ch in "})>]" and -1 or 0) if ch != ">" or TYPES[i - 1] != "=" else 0
        if depth == 1 and ch not in "{":
            top.append(ch)
        i += 1
    return re.findall(r"(?:^|[;\n{])\s*(\w+)\??:", "".join(top))


def test_variant_row_fields_present_in_demo():
    row = json.loads((DEMO / "variants.json").read_text())["items"][0]
    assert set(interface_fields("VariantRow")) <= set(row)


def test_analysis_row_fields_present_in_demo():
    row = json.loads((DEMO / "analyses.json").read_text())["items"][0]
    assert set(interface_fields("AnalysisRow")) <= set(row)
