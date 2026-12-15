"use client";
import { useState } from "react";
import { Badge, Button, Card, DataTable, ErrorState, Field, Loading, PageHeader, SyntheticTag, type Column } from "@/components/ui";
import { ThemeToggle } from "@/components/shell";
import { useAuth } from "@/lib/auth";
import { humanize } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Page } from "@/lib/types";

type Tab = "profile" | "profiles" | "refs";
const ADMIN_TABS: [Tab, string][] = [["profiles", "Pipeline profiles"], ["refs", "Reference datasets"]];

function Table({ path, cols, caption }: { path: string; cols: Column<any>[]; caption: string }) {
  const { data, error, loading, reload } = useApi<Page<any>>(path, { page_size: 100 });
  if (error) return <ErrorState error={error} retry={reload} />;
  if (loading && !data) return <Loading />;
  return data ? <DataTable columns={cols} rows={data.items} caption={caption} rowKey={(r: any, i) => r.id ?? String(i)} /> : null;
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
      {tab === "profiles" && <Card title="Pipeline profiles" id="pp"><Table path="/pipeline-profiles" caption="Pipeline profiles" cols={[{ key: "name", header: "Profile" }, { key: "version", header: "Version" }, { key: "is_active", header: "Active", render: (r: any) => (r.is_active ? "Yes" : "No") }, { key: "config", header: "Config", render: (r: any) => <code className="mono small">{JSON.stringify(r.config).slice(0, 160)}…</code> }]} /></Card>}
      {tab === "refs" && <Card title="Reference datasets" id="rd"><Table path="/reference-datasets" caption="Reference datasets" cols={[{ key: "name", header: "Name", render: (r: any) => <>{r.name} {r.synthetic && <SyntheticTag />}</> }, { key: "kind", header: "Kind", render: (r: any) => humanize(r.kind) }, { key: "assembly", header: "Assembly" }, { key: "version", header: "Version" }, { key: "status", header: "Status" }, { key: "license", header: "Licence" }]} /></Card>}
    </>
  );
}
