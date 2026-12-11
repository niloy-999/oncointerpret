"use client";
import { useState, type FormEvent } from "react";
import { Badge, Button, Card, DataTable, ErrorState, Field, Loading, PageHeader, SyntheticTag, type Column } from "@/components/ui";
import { ThemeToggle } from "@/components/shell";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtDateTime, humanize } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Page } from "@/lib/types";

type Tab = "profile" | "users" | "profiles" | "refs" | "jobs" | "audit";
const ADMIN_TABS: [Tab, string][] = [["users", "Users"], ["profiles", "Pipeline profiles"], ["refs", "Reference datasets"], ["jobs", "Jobs"], ["audit", "Audit log"]];

function Table({ path, cols, caption }: { path: string; cols: Column<any>[]; caption: string }) {
  const { data, error, loading, reload } = useApi<Page<any>>(path, { page_size: 100 });
  if (error) return <ErrorState error={error} retry={reload} />;
  if (loading && !data) return <Loading />;
  return data ? <DataTable columns={cols} rows={data.items} caption={caption} rowKey={(r: any, i) => r.id ?? String(i)} /> : null;
}

function Users() {
  const { data, reload } = useApi<Page<any>>("/admin/users", { page_size: 100 });
  const [f, setF] = useState({ email: "", full_name: "", role: "analyst", password: "" });
  const [err, setErr] = useState<string | null>(null);
  async function create(e: FormEvent) { e.preventDefault(); setErr(null); try { await api.post("/admin/users", f); setF({ email: "", full_name: "", role: "analyst", password: "" }); reload(); } catch (x) { setErr(x instanceof ApiError ? x.message : "Failed"); } }
  const toggle = (u: any) => api.patch(`/admin/users/${u.id}`, { is_active: !u.is_active }).then(reload).catch((x: ApiError) => setErr(x.message));
  const cols: Column<any>[] = [{ key: "full_name", header: "Name" }, { key: "email", header: "Email" }, { key: "roles", header: "Role", render: (r) => r.roles.join(", ") }, { key: "is_active", header: "Active", render: (r) => <Badge tone={r.is_active ? "green" : "neutral"}>{r.is_active ? "Active" : "Disabled"}</Badge> },
    { key: "last_login_at", header: "Last login", render: (r) => fmtDateTime(r.last_login_at) }, { key: "id", header: "", render: (r) => <Button onClick={() => toggle(r)}>{r.is_active ? "Disable" : "Enable"}</Button> }];
  return (
    <div className="stack">
      <Card title="Create user" id="cu"><form onSubmit={create} className="stack"><div className="two-col">
        <Field label="Email" htmlFor="u-e"><input id="u-e" type="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
        <Field label="Full name" htmlFor="u-n"><input id="u-n" required value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></Field>
        <Field label="Role" htmlFor="u-r"><select id="u-r" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>{["admin", "analyst", "reviewer", "viewer"].map((r) => <option key={r}>{r}</option>)}</select></Field>
        <Field label="Initial password" htmlFor="u-p" hint="At least 12 characters"><input id="u-p" type="password" minLength={12} required autoComplete="new-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field></div>
        {err && <p className="form-error" role="alert">{err}</p>}<div><Button type="submit" variant="primary">Create user</Button></div></form></Card>
      <Card title="Users" id="ul">{data && <DataTable columns={cols} rows={data.items} caption="Users" />}</Card>
    </div>
  );
}

export default function SettingsPage() {
  const { user, info } = useAuth();
  const isAdmin = !!user?.roles.includes("admin");
  const [tab, setTab] = useState<Tab>("profile");
  return (
    <>
      <PageHeader title="Settings" subtitle="Profile, appearance, and administration." />
      <div className="tabs" role="tablist"><button role="tab" aria-selected={tab === "profile"} onClick={() => setTab("profile")}>Profile</button>{isAdmin && ADMIN_TABS.map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{l}</button>)}</div>
      {tab === "profile" && (
        <Card title="Your account" id="acct"><dl className="kv"><dt>Name</dt><dd>{user?.full_name}</dd><dt>Email</dt><dd>{user?.email}</dd><dt>Roles</dt><dd className="chips">{user?.roles.map((r) => <Badge key={r} tone="blue">{r}</Badge>)}</dd>
          <dt>Theme</dt><dd><ThemeToggle /></dd><dt>Application</dt><dd>{info?.app_name} {info?.version} · {info?.environment}{info?.synthetic_mode && <> <SyntheticTag /></>}</dd><dt>Queue</dt><dd>{info?.queue}</dd></dl></Card>
      )}
      {tab === "users" && <Users />}
      {tab === "profiles" && <Card title="Pipeline profiles" id="pp"><Table path="/pipeline-profiles" caption="Pipeline profiles" cols={[{ key: "name", header: "Profile" }, { key: "version", header: "Version" }, { key: "is_active", header: "Active", render: (r: any) => (r.is_active ? "Yes" : "No") }, { key: "config", header: "Config", render: (r: any) => <code className="mono small">{JSON.stringify(r.config).slice(0, 160)}…</code> }]} /></Card>}
      {tab === "refs" && <Card title="Reference datasets" id="rd"><Table path="/reference-datasets" caption="Reference datasets" cols={[{ key: "name", header: "Name", render: (r: any) => <>{r.name} {r.synthetic && <SyntheticTag />}</> }, { key: "kind", header: "Kind", render: (r: any) => humanize(r.kind) }, { key: "assembly", header: "Assembly" }, { key: "version", header: "Version" }, { key: "status", header: "Status" }, { key: "license", header: "Licence" }]} /></Card>}
      {tab === "jobs" && <Card title="Jobs" id="jb"><Table path="/admin/jobs" caption="Jobs" cols={[{ key: "case_code", header: "Case" }, { key: "status", header: "Status" }, { key: "stage", header: "Stage" }, { key: "attempts", header: "Attempts" }, { key: "created_at", header: "Created", render: (r: any) => fmtDateTime(r.created_at) }, { key: "error_code", header: "Error", render: (r: any) => r.error_code ?? "—" }]} /></Card>}
      {tab === "audit" && <Card title="Audit log (append-only)" id="au"><Table path="/admin/audit" caption="Audit log" cols={[{ key: "at", header: "When", render: (r: any) => fmtDateTime(r.at) }, { key: "actor", header: "Actor" }, { key: "action", header: "Action" }, { key: "entity", header: "Entity" }, { key: "detail", header: "Detail" }]} /></Card>}
    </>
  );
}
