"use client";
import { useState, type FormEvent } from "react";
import { Button, ButtonLink, Card, DataTable, ErrorState, Field, Loading, PageHeader, StatusChip, SyntheticTag, type Column } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtDateTime, fmtNumber } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { Link, useParams } from "@/lib/nav";
import type { AnalysisRow, CaseDetail, SampleRow } from "@/lib/types";

export default function CasePage() {
  const { id } = useParams() as { id: string };
  const { can } = useAuth();
  const { data: c, error, loading, reload } = useApi<CaseDetail>(`/cases/${id}`);
  const [show, setShow] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [f, setF] = useState({ sample_code: "", sample_type: "TUMOR", assay_type: "", panel_name: "", callable_bases: "", reference_build: "GRCh38", vcf_sample_name: "", normal_sample: "" });
  async function add(e: FormEvent) {
    e.preventDefault(); setErr(null);
    try { await api.post(`/cases/${id}/samples`, { ...f, callable_bases: f.callable_bases ? Number(f.callable_bases) : null, normal_sample: f.normal_sample || null, vcf_sample_name: f.vcf_sample_name || null }); setShow(false); reload(); }
    catch (x) { setErr(x instanceof ApiError ? x.message : "Could not add sample"); }
  }
  if (loading && !c) return <Loading />;
  if (error) return <ErrorState error={error} retry={reload} />;
  if (!c) return null;
  const sc: Column<SampleRow>[] = [
    { key: "sample_code", header: "Sample" }, { key: "sample_type", header: "Type" }, { key: "assay_type", header: "Assay", render: (r) => `${r.assay_type ?? "—"} / ${r.panel_name ?? "—"}` },
    { key: "callable_bases", header: "Callable bases", align: "right", render: (r) => (r.callable_bases ? fmtNumber(r.callable_bases) : "not defined") }, { key: "reference_build", header: "Build" },
    { key: "normal_sample", header: "Matched normal", render: (r) => r.normal_sample ?? "—" }, { key: "id", header: "", render: (r) => can("analysis:run") ? <Link href={`/new-analysis?case=${c.id}&sample=${r.id}`}>Analyze</Link> : null },
  ];
  const ac: Column<AnalysisRow>[] = [
    { key: "id", header: "Run", render: (r) => <Link href={`/analyses/${r.id}`}>{r.id.slice(0, 8)}</Link> }, { key: "sample_code", header: "Sample" }, { key: "status", header: "Status", render: (r) => <StatusChip status={r.status} /> },
    { key: "created_at", header: "Created", render: (r) => fmtDateTime(r.created_at) }, { key: "n_variants", header: "Variants", align: "right", render: (r) => r.n_variants ?? "—" },
  ];
  return (
    <>
      <PageHeader title={c.case_code} subtitle={<>{c.project_name} · {c.tumor_type ?? "tumor type not set"} {c.synthetic && <SyntheticTag />}</>} actions={can("case:write") ? <Button onClick={() => setShow(!show)}>Add sample</Button> : <ButtonLink href="/cases">Back</ButtonLink>} />
      <div className="stack">
        {show && (
          <Card title="Add sample" id="as"><form onSubmit={add} className="stack"><div className="two-col">
            <Field label="Sample code" htmlFor="s-c"><input id="s-c" required value={f.sample_code} onChange={(e) => setF({ ...f, sample_code: e.target.value })} /></Field>
            <Field label="Sample type" htmlFor="s-t"><select id="s-t" value={f.sample_type} onChange={(e) => setF({ ...f, sample_type: e.target.value })}>{["TUMOR", "NORMAL", "GERMLINE", "OTHER"].map((t) => <option key={t}>{t}</option>)}</select></Field>
            <Field label="Assay type" htmlFor="s-a"><input id="s-a" value={f.assay_type} onChange={(e) => setF({ ...f, assay_type: e.target.value })} placeholder="WES / panel / WGS" /></Field>
            <Field label="Panel name" htmlFor="s-p"><input id="s-p" value={f.panel_name} onChange={(e) => setF({ ...f, panel_name: e.target.value })} /></Field>
            <Field label="Callable bases" htmlFor="s-cb" hint="Required for TMB. Leave empty if unknown: TMB will be reported as not computable."><input id="s-cb" type="number" min="1" value={f.callable_bases} onChange={(e) => setF({ ...f, callable_bases: e.target.value })} /></Field>
            <Field label="Reference build" htmlFor="s-rb"><input id="s-rb" required value={f.reference_build} onChange={(e) => setF({ ...f, reference_build: e.target.value })} /></Field>
            <Field label="VCF sample column" htmlFor="s-vs" hint="Required for multi-sample VCFs"><input id="s-vs" value={f.vcf_sample_name} onChange={(e) => setF({ ...f, vcf_sample_name: e.target.value })} /></Field>
            <Field label="Matched normal column" htmlFor="s-n"><input id="s-n" value={f.normal_sample} onChange={(e) => setF({ ...f, normal_sample: e.target.value })} /></Field>
          </div>{err && <p className="form-error" role="alert">{err}</p>}<div><Button type="submit" variant="primary">Add sample</Button></div></form></Card>
        )}
        <Card title="Samples" id="smp"><DataTable columns={sc} rows={c.samples} caption="Samples" /></Card>
        <Card title="Analyses" id="ans"><DataTable columns={ac} rows={c.analyses} caption="Analyses" empty={<p className="muted">No analyses yet.</p>} /></Card>
      </div>
    </>
  );
}
