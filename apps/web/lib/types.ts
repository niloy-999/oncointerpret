// API contract shared by the FastAPI backend, the static demo exporter and the UI. Keep in sync with docs/api-contracts.md.
export type Role = "admin" | "analyst" | "reviewer" | "viewer";
export interface User { id: string; email: string; full_name: string; title: string | null; roles: Role[]; permissions: string[]; is_active: boolean; status?: string }
export interface LoginResponse { access_token: string; token_type: "bearer"; expires_in: number; user: User }
export interface Page<T> { items: T[]; total: number; page: number; page_size: number }
export interface SystemInfo { app_name: string; version: string; org_name: string; org_tagline: string; environment: string; research_use_notice: string; db: "ok" | "error"; queue: string; synthetic_mode: boolean; time: string; signup_enabled?: boolean }

export type StageStatus = "PENDING" | "RUNNING" | "SUCCEEDED" | "FAILED" | "SKIPPED";
export type RunStatus = "QUEUED" | "RUNNING" | "COMPLETED" | "FAILED";
export type BiomarkerStatus = "AVAILABLE" | "NOT_COMPUTED" | "NOT_COMPUTABLE" | "NOT_AVAILABLE" | "FAILED";
export type SourceStatus = "AVAILABLE" | "STALE" | "UNAVAILABLE" | "LICENSE_REQUIRED" | "ASSEMBLY_MISMATCH" | "ERROR";
export type CandidateLevel = "CANDIDATE_HIGH" | "CANDIDATE" | "LOW_PRIORITY" | "INSUFFICIENT_EVIDENCE" | "NOT_ASSESSED" | "FILTERED_TECHNICAL";
export type ReviewStatus = "PENDING_REVIEW" | "REVIEWED" | "NEEDS_MORE_EVIDENCE" | "NOT_ASSESSED";

export interface Delta { value: number | null; previous: number | null; delta_pct: number | null }
export interface SourceBadge { name: string; status: SourceStatus; synthetic: boolean; reason?: string | null }
export interface BiomarkerItem { biomarker_type: "TMB" | "MSI" | "HRD"; status: BiomarkerStatus; value: number | null; unit: string | null; method: string; method_version: string; reason: string | null; limitations: string[]; details: Record<string, any>; parameters?: Record<string, any> }
export interface EvidenceSummary {
  clinvar: { assertion: string; review_status: string | null; id: string | null } | null;
  civic: { n: number; best_level: string | null; disease_matched: boolean } | null;
  gnomad: { af: number | null } | null;
}
export interface TopCandidate {
  sample_variant_id: string; analysis_id: string; gene_symbol: string | null; hgvs_c: string | null; hgvs_p: string | null; consequence: string | null;
  candidate_level: CandidateLevel; tier_hint: string | null; points: number; review_status: ReviewStatus; evidence: EvidenceSummary;
  therapeutic: { n_records: number; levels: string[]; therapies: string[]; disease_matched: boolean };
  reasons: { rule_id: string; text: string; points: number }[]; synthetic: boolean; notice: string;
}
export interface DashboardSummary {
  generated_at: string; window_days: number; scope: string;
  totals: {
    analyses: Delta;
    success_rate: { value: number | null; completed: number; failed: number; denominator: number; previous: number | null; delta_pts: number | null };
    avg_runtime_seconds: { value: number | null; n: number; previous: number | null; delta_pct: number | null };
    sources: { available: number; configured: number; items: SourceBadge[] };
  };
  series: { labels: string[]; analyses: number[]; successful: number[] };
  latest_analysis: { id: string; case_code: string; sample_code: string; status: RunStatus; finished_at: string | null; tumor_type: string | null; synthetic: boolean } | null;
  biomarkers: { analysis_id: string; case_code: string; items: BiomarkerItem[] } | null;
  top_genes: { denominator: number; scope: string; items: { gene: string; n_analyses: number; pct: number }[] };
  top_candidate: TopCandidate | null;
  latest_report: { id: string; analysis_id: string; filename: string; format: string; created_at: string; sections: { label: string; included: boolean }[] } | null;
  alerts: { level: "info" | "warning" | "error"; message: string; href: string | null }[];
  counts: { pending_review: number; failed_runs: number };
}

export interface StageRecord { name: string; status: StageStatus; attempt: number; tool: string | null; tool_version: string | null; started_at: string | null; finished_at: string | null; duration_seconds: number | null; error: { code: string; message: string } | null; reused?: boolean }
export interface AnalysisRow { id: string; case_id: string; case_code: string; sample_id: string; sample_code: string; sample_type: string; status: RunStatus; current_stage: string | null; created_at: string; started_at: string | null; finished_at: string | null; duration_seconds: number | null; pipeline_version: string; profile_name: string; reference_build: string; n_variants: number | null; synthetic: boolean; error_code: string | null }
export interface AnalysisDetail extends AnalysisRow { stages: StageRecord[]; validation: { status: string; n_records: number; issues: { code: string; severity: string; message: string; line: number | null }[] } | null; summary: Record<string, any> | null; sources: any[]; config_snapshot_sha256: string | null; input: { filename: string; sha256: string; size_bytes: number } | null; error: { code: string; message: string } | null; limitations: string[] }

export interface VariantRow {
  id: string; analysis_id: string; case_code: string; sample_code: string; key: string; chrom: string; pos: number; ref: string; alt: string; variant_class: string;
  gene_symbol: string | null; hgvs_c: string | null; hgvs_p: string | null; consequence: string | null; impact: string | null; vaf: number | null; depth: number | null;
  filter_status: "PASS" | "FILTERED"; filter_reasons: string[]; clinvar: string | null; gnomad_af: number | null; evidence_count: number; candidate_level: CandidateLevel; points: number; tier_hint: string | null; review_status: ReviewStatus; synthetic: boolean;
}
export interface EvidenceRecord { source: string; source_record_id: string | null; source_url: string | null; evidence_category: string; evidence_type: string | null; disease_context: string | null; therapy: string | null; evidence_level: string | null; assertion: string | null; direction: string | null; significance: string | null; statement: string | null; review_status: string | null; review_stars: number | null; retrieved_at: string | null; source_release: string | null; parser_version: string; payload: Record<string, any> }
export interface NoteEntry { id: string; note: string; created_by: string; created_at: string }
export interface ReviewEntry { id: string; review_status: ReviewStatus; classification: string | null; tier: string | null; rationale: string; reviewed_by: string; reviewed_at: string }
export interface VariantDetail extends VariantRow {
  assembly: string; original: Record<string, any>; normalization_changed: boolean; ref_depth: number | null; alt_depth: number | null; qual: number | null; genotype: string | null; qc_notes: string[]; normal: Record<string, any> | null;
  annotations: Record<string, any>[]; evidence: EvidenceRecord[]; assessment: { reasons: { rule_id: string; text: string; points: number }[]; rule_set_version: string; tier_hint_basis: string | null; notice: string; evidence_state: string; population_class: string };
  cohort: Record<string, any> | null; reviews: ReviewEntry[]; notes: NoteEntry[];
}
export interface CaseRow { id: string; project_id: string; project_name: string; case_code: string; tumor_type: string | null; disease_ontology_id: string | null; created_at: string; n_samples: number; n_analyses: number; synthetic: boolean }
export interface SampleRow { id: string; sample_code: string; sample_type: string; assay_type: string | null; panel_name: string | null; callable_bases: number | null; reference_build: string; vcf_sample_name: string | null; normal_sample: string | null }
export interface CaseDetail extends CaseRow { samples: SampleRow[]; analyses: AnalysisRow[] }
export interface ProjectRow { id: string; name: string; description: string | null; created_at: string; n_cases: number; role: string }
export interface SourceInfo { name: string; kind: string; status: SourceStatus; reason: string | null; release_version: string | null; retrieved_at: string | null; assembly: string | null; coverage: string | null; terms_url: string | null; n_records: number; synthetic: boolean }
export interface ReportRow { id: string; analysis_id: string; case_code: string; sample_code: string; format: string; filename: string; sha256: string; size_bytes: number; created_at: string; created_by: string }
export interface SearchResults { genes: { gene: string; n_variants: number }[]; variants: VariantRow[]; cases: CaseRow[] }
