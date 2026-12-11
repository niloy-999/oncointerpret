"use client";
import { useState, type FormEvent } from "react";
import { Button, ButtonLink, Card, DataTable, ErrorState, Field, Loading, PageHeader, Pagination, SyntheticTag, type Column } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtDateTime } from "@/lib/format";
import { useApi, useDebounced } from "@/lib/hooks";
import { Link } from "@/lib/nav";
import type { CaseRow, Page, ProjectRow } from "@/lib/types";

export default function CasesPage() {
  const { can } = useAuth();
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [show, setShow] = useState(false);
  const dq = useDebounced(q);
  const { data, error, loading, reload } = useApi<Page<CaseRow>>("/cases", { q: dq, page, page_size: 25, sort: "created_at", order: "desc" });
  const { data: projects } = useApi<Page<ProjectRow>>("/projects");
  const [f, setF] = useState({ project_id: "", case_code: "", tumor_type: "", disease_ontology_id: "" });
  const [err, setErr] = useState<string | null>(null);
  async function create(e: FormEvent) {
    e.preventDefault(); setErr(null);
    try { await api.post("/cases", { ...f, project_id: f.project_id || projects?.items[0]?.id }); setShow(false); setF({ ...f, case_code: "" }); reload(); }
    catch (x) { setErr(x instanceof ApiError ? x.message : "Could not create case"); }
  }
  const cols: Column<CaseRow>[] = [
    { key: "case_code", header: "Case", render: (r) => <Link href={`/cases/${r.id}`}>{r.case_code}</Link> }, { key: "project_name", header: "Project" },
    { key: "tumor_type", header: "Tumor type (context)", render: (r) => <>{r.tumor_type ?? "—"} {r.synthetic && <SyntheticTag />}</> },
    { key: "n_samples", header: "Samples", align: "right" }, { key: "n_analyses", header: "Analyses", align: "right" }, { key: "created_at", header: "Created", render: (r) => fmtDateTime(r.created_at) },
  ];
  return (
    <>
      <PageHeader title="Cases" subtitle="Cases hold samples; use pseudonymous codes only, never direct patient identifiers." actions={<><ButtonLink href="/projects">Projects</ButtonLink>{can("case:write") && <Button variant="primary" onClick={() => setShow(!show)}>New case</Button>}</>} />
      {show && (
        <Card title="New case" id="nc"><form onSubmit={create} className="stack">
          <div className="two-col">
            <Field label="Project" htmlFor="c-p"><select id="c-p" value={f.project_id} onChange={(e) => setF({ ...f, project_id: e.target.value })}>{projects?.items.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Field>
            <Field label="Case code (pseudonymous)" htmlFor="c-c"><input id="c-c" required pattern="[A-Za-z0-9._\-]{2,64}" value={f.case_code} onChange={(e) => setF({ ...f, case_code: e.target.value })} /></Field>
            <Field label="Tumor type (context)" htmlFor="c-t"><input id="c-t" value={f.tumor_type} onChange={(e) => setF({ ...f, tumor_type: e.target.value })} /></Field>
            <Field label="Disease ontology ID" htmlFor="c-d" hint="e.g. a DOID; used to match disease-specific evidence"><input id="c-d" value={f.disease_ontology_id} onChange={(e) => setF({ ...f, disease_ontology_id: e.target.value })} /></Field>
          </div>
          {err && <p className="form-error" role="alert">{err}</p>}<div><Button type="submit" variant="primary">Create case</Button></div></form></Card>
      )}
      <Card>
        <div className="filters"><Field label="Search" htmlFor="c-q"><input id="c-q" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} placeholder="Case code or tumor type" /></Field></div>
        {error && <ErrorState error={error} retry={reload} />}
        {loading && !data ? <Loading /> : data && <><DataTable columns={cols} rows={data.items} caption="Cases" /><Pagination page={data.page} pageSize={data.page_size} total={data.total} onPage={setPage} /></>}
      </Card>
    </>
  );
}
