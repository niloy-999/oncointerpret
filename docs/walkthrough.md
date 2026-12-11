# Demo walkthrough (synthetic data)

Seeded by `make up` (or visible read-only with `make static-demo`). Project **Demo Precision Oncology**, three fictional cases:

| Case | Input | What it demonstrates |
|---|---|---|
| `CASE-DEMO-001` | tumor-only VCF, **no callable territory** | 20 variants incl. 3 filtered (low depth, caller filter, no-call) · **TMB = NOT_COMPUTABLE** (reason shown) · MSI/HRD not available |
| `CASE-DEMO-002` | tumor + matched normal, 1.0 Mb territory | 7 variants · **TMB 4.0 mut/Mb** (2 germline-in-normal and 1 synonymous excluded, shown) |
| `CASE-DEMO-003` | VCF with a corrupted REF allele | run **FAILS at VALIDATING** with `E_REF_MISMATCH`; later stages stay PENDING; Retry is offered |

1. **Dashboard** — metrics derive from these runs (success rate 2 of 3 finished runs; sources 4/6 with OncoKB/COSMIC `LICENSE_REQUIRED`).
2. **Analysis History → CASE-DEMO-003** — validation errors with line numbers; nothing downstream ran.
3. **Variants** — filter by level; open `SYNG1 c.119G>A (p.Arg40Gln)`: QC, rule-by-rule points, annotation, source records with release/retrieval, cohort context (14/50 samples have SYNG1 mutations; exact change in 6) .
4. **Add a note**, then (as `reviewer@example.org`) **save a decision**: an empty rationale is refused; the history is append-only.
5. **Analysis → Generate report** → **Reports** → preview HTML / download PDF (see `docs/sample-report/`).
6. **Biomarkers** — TMB arithmetic and exclusions; the MSI import form (creates a new run recording an *imported* result).
7. **Knowledge Base** — per-source release, assembly, coverage and terms; subset snapshots are labelled.

Every evidence record in this demo is **fictional** (accessions `SYN****`, `EID900*`, therapies `DEMO-THERAPY-A/B`).
