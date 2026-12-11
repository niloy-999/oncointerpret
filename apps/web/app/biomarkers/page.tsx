"use client";
import { Suspense, useState, type FormEvent } from "react";
import { Badge, Button, Card, EmptyState, ErrorState, Field, Loading, PageHeader } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtNumber, humanize } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { useRouter, useSearchParams } from "@/lib/nav";
import type { AnalysisRow, BiomarkerItem, Page } from "@/lib/types";

const TONE: Record<string, "green" | "amber" | "red" | "neutral"> = { AVAILABLE: "green", NOT_COMPUTABLE: "amber", NOT_AVAILABLE: "neutral", NOT_COMPUTED: "neutral", FAILED: "red" };

function MsiImport({ analysisId }: { analysisId: string }) {
  const router = useRouter();
  const [f, setF] = useState({ tool_name: "", tool_version: "", input_type: "BAM", score: "", threshold: "", category: "MSS", qc_pass: true, unit: "" });
  const [err, setErr] = useState<string | null>(null);
  async function submit(e: FormEvent) {
    e.preventDefault(); setErr(null);
    try {
      const r = await api.post<AnalysisRow>(`/analyses/${analysisId}/msi-import`, { ...f, score: Number(f.score), threshold: Number(f.threshold) });
      router.push(`/analyses/${r.id}`);
    } catch (x) { setErr(x instanceof ApiError ? x.message : "Import failed"); }
  }
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  return (
    <Card title="Import an MSI result" id="msi">
      <p className="muted small">MSI is never inferred from a small-variant VCF. Enter the output of a dedicated MSI method; a new analysis run is created that records it as an imported result.</p>
      <form onSubmit={submit} className="stack">
        <div className="two-col">
          <Field label="Tool name" htmlFor="m-tn"><input id="m-tn" required value={f.tool_name} onChange={set("tool_name")} placeholder="e.g. MSIsensor-pro" /></Field>
          <Field label="Tool version" htmlFor="m-tv"><input id="m-tv" required value={f.tool_version} onChange={set("tool_version")} /></Field>
          <Field label="Input type" htmlFor="m-it"><input id="m-it" required value={f.input_type} onChange={set("input_type")} /></Field>
          <Field label="Score" htmlFor="m-sc"><input id="m-sc" required type="number" step="any" value={f.score} onChange={set("score")} /></Field>
          <Field label="Tool threshold" htmlFor="m-th"><input id="m-th" required type="number" step="any" value={f.threshold} onChange={set("threshold")} /></Field>
          <Field label="Category" htmlFor="m-ct"><select id="m-ct" value={f.category} onChange={set("category")}>{["MSI-H", "MSS", "MSI-L", "INDETERMINATE"].map((c) => <option key={c}>{c}</option>)}</select></Field>
          <Field label="Score unit (optional)" htmlFor="m-un"><input id="m-un" value={f.unit} onChange={set("unit")} placeholder="% unstable sites" /></Field>
        </div>
        <label className="check"><input type="checkbox" checked={f.qc_pass} onChange={set("qc_pass")} /> Upstream QC passed</label>
        {err && <p className="form-error" role="alert">{err}</p>}
        <div><Button type="submit" variant="primary">Import and re-run</Button></div>
      </form>
    </Card>
  );
}

function Inner() {
  const sp = useSearchParams();
  const router = useRouter();
  const { can } = useAuth();
  const aid = sp.get("analysis") ?? "";
  const { data: runs } = useApi<Page<AnalysisRow>>("/analyses", { status: "COMPLETED", page_size: 100 });
  const { data, error, loading, reload } = useApi<Page<BiomarkerItem>>(aid ? `/analyses/${aid}/biomarkers` : null);
  return (
    <>
      <PageHeader title="Biomarkers" subtitle="Each biomarker shows its state, method, policy, and limitations. States are never inferred." />
      <div className="filters"><Field label="Analysis" htmlFor="b-a"><select id="b-a" value={aid} onChange={(e) => router.push(`/biomarkers?analysis=${e.target.value}`)}><option value="">Select an analysis…</option>{runs?.items.map((r) => <option key={r.id} value={r.id}>{r.case_code} · {r.sample_code}</option>)}</select></Field></div>
      {!aid && <EmptyState title="Choose a completed analysis" />}
      {error && <ErrorState error={error} retry={reload} />}
      {aid && loading && !data && <Loading />}
      <div className="stack">
        {data?.items.map((b) => (
          <Card key={b.biomarker_type} title={`${b.biomarker_type}`} id={`b-${b.biomarker_type}`} actions={<Badge tone={TONE[b.status]}>{humanize(b.status)}</Badge>}>
            {b.value !== null ? <p style={{ fontSize: 28, fontWeight: 700, margin: "0 0 8px" }}>{fmtNumber(b.value, 2)} <span className="muted" style={{ fontSize: 15, fontWeight: 400 }}>{b.unit}</span></p> : <p className="muted">{b.reason}</p>}
            <dl className="kv"><dt>Method</dt><dd>{b.method} {b.method_version}</dd>
              {b.details?.numerator !== undefined && (<><dt>Calculation</dt><dd>{b.details.numerator} counted variants ÷ {fmtNumber(b.details.denominator_mb, 3)} Mb callable territory ({b.details.scope})</dd>
                <dt>Excluded</dt><dd>{Object.keys(b.details.excluded ?? {}).length ? Object.entries(b.details.excluded).map(([k, v]) => `${humanize(k)}: ${v}`).join(" · ") : "none"} · of {b.details.variants_considered} variants considered</dd>
                <dt>Germline handling</dt><dd>{humanize(b.details.resolved_germline_mode)}</dd></>)}
              {b.details?.reference_threshold && (<><dt>Reference threshold</dt><dd>{b.details.relation ?? b.details.reference_threshold.relation} {b.details.reference_threshold.value} {b.details.reference_threshold.unit} ({b.details.reference_threshold.label}; assay-dependent)</dd></>)}
              {b.details?.category && (<><dt>Imported category</dt><dd>{b.details.category} (tool threshold {b.details.threshold})</dd></>)}
            </dl>
            {b.limitations.length > 0 && <ul className="reasons" style={{ marginTop: 10 }}>{b.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul>}
          </Card>
        ))}
        {aid && can("analysis:run") && <MsiImport analysisId={aid} />}
      </div>
    </>
  );
}
export default function BiomarkersPage() { return <Suspense fallback={<Loading />}><Inner /></Suspense>; }
