# Dashboard design: mock-up → implementation

The supplied mock-up was treated as the **visual target, not as clinical content**. The look (dark navy palette, blue accent, card layout, gauges, area chart, sidebar, org/user cards, light/dark toggle) is preserved; every number, status and claim is bound to application data, and anything the mock-up asserted that software cannot honestly assert was replaced.

![dashboard](screenshots/01-dashboard-dark.png)

*Screenshots in this repository are rendered from the real UI components in **static demo mode** (data produced by actual pipeline runs on the synthetic dataset). They were not captured through the FastAPI/PostgreSQL stack, which could not be run in the build environment.*

| Mock-up element | Implementation | Why it differs |
|---|---|---|
| "Welcome back, Niloy 👋" | last token of the signed-in user's full name | data-driven |
| Total Analyses **24 (+12%)** | count of runs in the selected window; delta vs the previous equal window | shows "No prior period yet" instead of an invented/infinite change |
| Success Rate **92%** | completed ÷ (completed + failed), with "n of m finished runs" | denominator shown |
| Avg. Runtime **2.8 min (−18%)** | mean of `finished − started` for completed runs; adaptive units (ms/s/min) | synthetic runs take ~0.1 s; delta colour = improvement, not raw sign |
| **6 Databases Integrated** | "available / configured" (e.g. 4/6) + one dot per source, with tooltip status | COSMIC/OncoKB are `LICENSE_REQUIRED`, not counted as integrated |
| Analysis Overview chart | daily run counts (zero-filled), integer axis, hover tooltip, hidden data table for screen readers | honest sparse data is allowed to look sparse |
| Key Biomarkers rings **98% / 22% / 15%** | TMB value (mut/Mb, ring scale 0–40 stated), MSI/HRD rings show a **dashed "N/A"** unless a real value exists | the mock's percentages have no valid meaning; "TMB High" is assay-specific and not assigned; MSI is import-only; HRD not implemented |
| Top Gene Mutations **34.7 / 28.1 / 22.5 %** | share of completed analyses with a passing protein-altering variant in the gene, with the denominator printed | no unlabeled percentages |
| Variant Interpretation Summary: green ✓ "**Pathogenic Variant Detected** … FDA-approved therapy available" | neutral "**Top candidate for review**", automated level + tier *hint*, evidence chips with source/level, "Therapeutic evidence (research)", review status, "not an expert-reviewed interpretation" | software must not declare pathogenicity or therapy approval; research-use framing |
| Sample Report thumbnail | stylised document + checklist driven by the actual report/stage status; Download button | thumbnail is decorative; checklist is real |
| Sidebar org card "NeuroGen Healthcare Ltd." | `ONCO_ORG_NAME` / `ONCO_ORG_TAGLINE` settings | no hard-coded organisation or person |
| Bell badge, ⌘K search | alerts (failed runs, licence/stale sources, synthetic notice); global search (genes/variants/cases, Ctrl/⌘+K) | functional |
| (not in mock-up) | persistent "Research use only" pill + footer; "Synthetic demo data" tags | required safety messaging |

## States, responsiveness, accessibility
* Loading skeletons, empty states with guidance, error states with request id and retry on every data view; read-only demo mode explains why writes are refused.
* Layout: sidebar → off-canvas drawer ≤ 960 px; stat cards 4→2→1 columns; tables scroll inside their own region (no page-level horizontal scroll — verified at 390 px on all 16 routes).
* Keyboard: skip link, visible focus rings, `Esc` closes the drawer and restores focus, sortable headers are buttons with `aria-sort`; charts expose `role="img"` labels plus a data table; colour is never the only signal (badges carry text); `prefers-reduced-motion` respected.
* Themes: dark default (to match the mock-up), light available via the toggle and persisted.

## Not verified
Real-device/browser matrix, screen-reader testing and WCAG audit have **not** been performed (only automated rendering checks in headless Chromium).
