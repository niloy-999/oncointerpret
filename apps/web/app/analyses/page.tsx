"use client";
import { useState } from "react";
import { Card, DataTable, ErrorState, Field, Loading, PageHeader, Pagination, StatusChip, SyntheticTag, ButtonLink, type Column } from "@/components/ui";
import { fmtDateTime, fmtDuration } from "@/lib/format";
import { useApi, useDebounced } from "@/lib/hooks";
import { Link, useRouter } from "@/lib/nav";
import type { AnalysisRow, Page } from "@/lib/types";

export default function AnalysesPage() {
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const dq = useDebounced(q);
  const router = useRouter();
  const { data, error, loading, reload } = useApi<Page<AnalysisRow>>("/analyses", { q: dq, status, page, page_size: 25, sort: "created_at", order: "desc" });
  const cols: Column<AnalysisRow>[] = [
    { key: "case_code", header: "Case", render: (r) => <Link href={`/cases/${r.case_id}`}>{r.case_code}</Link> },
    { key: "sample_code", header: "Sample", render: (r) => <>{r.sample_code} {r.synthetic && <SyntheticTag />}</> },
    { key: "status", header: "Status", render: (r) => <StatusChip status={r.status} /> },
    { key: "current_stage", header: "Stage", render: (r) => r.current_stage ?? "—" },
    { key: "created_at", header: "Created", render: (r) => fmtDateTime(r.created_at) },
    { key: "duration_seconds", header: "Runtime", align: "right", render: (r) => fmtDuration(r.duration_seconds) },
    { key: "n_variants", header: "Variants", align: "right", render: (r) => r.n_variants ?? "—" },
    { key: "reference_build", header: "Build" },
    { key: "pipeline_version", header: "Pipeline" },
  ];
  return (
    <>
      <PageHeader title="Analysis History" subtitle="Every run with its status, stage, and pipeline version." actions={<ButtonLink href="/new-analysis" variant="primary">New analysis</ButtonLink>} />
      <Card>
        <div className="filters">
          <Field label="Search" htmlFor="a-q"><input id="a-q" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} placeholder="Case or sample code" /></Field>
          <Field label="Status" htmlFor="a-s"><select id="a-s" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}><option value="">Any</option>{["QUEUED", "RUNNING", "COMPLETED", "FAILED"].map((s) => <option key={s} value={s}>{s.toLowerCase()}</option>)}</select></Field>
        </div>
        {error && <ErrorState error={error} retry={reload} />}
        {loading && !data ? <Loading /> : data && <><DataTable columns={cols} rows={data.items} caption="Analyses" onRowClick={(r) => router.push(`/analyses/${r.id}`)} /><Pagination page={data.page} pageSize={data.page_size} total={data.total} onPage={setPage} /></>}
      </Card>
    </>
  );
}
