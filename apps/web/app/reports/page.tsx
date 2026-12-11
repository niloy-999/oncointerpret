"use client";
import { useState } from "react";
import { Button, Card, DataTable, Drawer, ErrorState, Loading, PageHeader, ResearchNotice, type Column } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { fmtBytes, fmtDateTime } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Page, ReportRow } from "@/lib/types";

export default function ReportsPage() {
  const { data, error, loading, reload } = useApi<Page<ReportRow>>("/reports");
  const [msg, setMsg] = useState<string | null>(null);
  const [html, setHtml] = useState<string | null>(null);
  const [title, setTitle] = useState("");
  const dl = (r: ReportRow) => api.download(`/reports/${r.id}/download`, r.filename).catch((e: ApiError) => setMsg(e.message));
  const preview = (r: ReportRow) => api.text(`/reports/${r.id}/preview`).then((t) => { setTitle(`${r.case_code} · ${r.filename}`); setHtml(t); }).catch((e: ApiError) => setMsg(e.message));
  const cols: Column<ReportRow>[] = [
    { key: "case_code", header: "Case" }, { key: "sample_code", header: "Sample" }, { key: "format", header: "Format", render: (r) => r.format.toUpperCase() }, { key: "filename", header: "File" },
    { key: "size_bytes", header: "Size", align: "right", render: (r) => fmtBytes(r.size_bytes) }, { key: "created_at", header: "Created", render: (r) => fmtDateTime(r.created_at) }, { key: "created_by", header: "By" },
    { key: "id", header: "", render: (r) => <span className="chips">{r.format === "html" && <Button onClick={() => preview(r)}>Preview</Button>}<Button onClick={() => dl(r)}>Download</Button></span> },
  ];
  return (
    <>
      <PageHeader title="Reports" subtitle="Reports carry provenance, source versions, biomarker states, limitations, and the research-use notice. Generate them from a completed analysis." />
      {msg && <p className="notice" role="status">{msg}</p>}
      <Card>{error && <ErrorState error={error} retry={reload} />}{loading && !data ? <Loading /> : data && <DataTable columns={cols} rows={data.items} caption="Reports" rowKey={(r) => r.id} />}<div style={{ marginTop: 12 }}><ResearchNotice text="Downloads and previews are recorded in the audit log." /></div></Card>
      <Drawer open={html !== null} onClose={() => setHtml(null)} title={title} wide>{html !== null && <iframe title="Report preview" sandbox="" srcDoc={html} style={{ width: "100%", height: "78vh", border: "1px solid var(--border)", borderRadius: 8, background: "#fff" }} />}</Drawer>
    </>
  );
}
