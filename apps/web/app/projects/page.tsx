"use client";
import { useState, type FormEvent } from "react";
import { Button, ButtonLink, Card, DataTable, ErrorState, Field, Loading, PageHeader, type Column } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtDateTime } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Page, ProjectRow } from "@/lib/types";

export default function ProjectsPage() {
  const { can } = useAuth();
  const { data, error, loading, reload } = useApi<Page<ProjectRow>>("/projects");
  const [f, setF] = useState({ name: "", description: "" });
  const [err, setErr] = useState<string | null>(null);
  async function create(e: FormEvent) { e.preventDefault(); setErr(null); try { await api.post("/projects", f); setF({ name: "", description: "" }); reload(); } catch (x) { setErr(x instanceof ApiError ? x.message : "Failed"); } }
  const cols: Column<ProjectRow>[] = [{ key: "name", header: "Project" }, { key: "description", header: "Description" }, { key: "n_cases", header: "Cases", align: "right" }, { key: "role", header: "Your role" }, { key: "created_at", header: "Created", render: (r) => fmtDateTime(r.created_at) }];
  return (
    <>
      <PageHeader title="Projects" subtitle="Access is granted per project. You only see projects you are a member of." actions={<ButtonLink href="/cases">Cases</ButtonLink>} />
      <div className="stack">
        {can("project:write") && <Card title="New project" id="np"><form onSubmit={create} className="stack"><div className="two-col"><Field label="Name" htmlFor="p-n"><input id="p-n" required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field><Field label="Description" htmlFor="p-d"><input id="p-d" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field></div>{err && <p className="form-error" role="alert">{err}</p>}<div><Button type="submit" variant="primary">Create project</Button></div></form></Card>}
        <Card>{error && <ErrorState error={error} retry={reload} />}{loading && !data ? <Loading /> : data && <DataTable columns={cols} rows={data.items} caption="Projects" />}</Card>
      </div>
    </>
  );
}
