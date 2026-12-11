# Entity-relationship diagram

_Generated from foreign keys in `models.py`._

```mermaid
erDiagram
    analysis_runs ||--o{ analysis_runs : has
    files ||--o{ analysis_runs : has
    pipeline_profiles ||--o{ analysis_runs : has
    reference_datasets ||--o{ analysis_runs : has
    samples ||--o{ analysis_runs : has
    users ||--o{ analysis_runs : has
    analysis_runs ||--o{ biomarker_results : has
    projects ||--o{ cases : has
    users ||--o{ cases : has
    cohort_studies ||--o{ cohort_observations : has
    samples ||--o{ files : has
    users ||--o{ files : has
    analysis_runs ||--o{ gene_drug_evidence : has
    analysis_runs ||--o{ pipeline_stages : has
    projects ||--o{ project_members : has
    users ||--o{ project_members : has
    users ||--o{ projects : has
    analysis_runs ||--o{ reports : has
    users ||--o{ reports : has
    sample_variants ||--o{ review_decisions : has
    users ||--o{ review_decisions : has
    sample_variants ||--o{ review_notes : has
    users ||--o{ review_notes : has
    samples ||--o{ sample_relationships : has
    analysis_runs ||--o{ sample_variants : has
    samples ||--o{ sample_variants : has
    variants ||--o{ sample_variants : has
    cases ||--o{ samples : has
    roles ||--o{ user_roles : has
    users ||--o{ user_roles : has
    sample_variants ||--o{ variant_annotations : has
    evidence_sources ||--o{ variant_evidence : has
    sample_variants ||--o{ variant_evidence : has
```
