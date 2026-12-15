"use client";
import { useState, type FormEvent } from "react";
import { Badge, Button, Card, DataTable, Drawer, EmptyState, ErrorState, Field, Loading, PageHeader, Pagination, type Column, type Tone } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtDateTime, humanize } from "@/lib/format";
import { useApi, useDebounced } from "@/lib/hooks";
import type { Page } from "@/lib/types";

const ROLES = ["analyst", "reviewer", "viewer", "admin"];
const TONE: Record<string, Tone> = { ACTIVE: "green", PENDING: "amber", REJECTED: "red", SUSPENDED: "red" };
type Tab = "overview" | "approvals" | "users" | "activity" | "jobs";
interface AdminUser { id: string; email: string; full_name: string; organization: string | null; signup_reason: string | null; roles: string[]; status: string; created_at: string; last_activity_at: string | null; last_login_at: string | null; n_cases: number; n_runs: number }
interface UsersPage extends Page<AdminUser> { counts: Record<string, number> }
interface Event { id: string; at: string; actor: string; action: string; entity: string; ip: string | null; detail: string }
interface Overview { users: Record<string, number>; runs_7d: Record<string, number>; logins_24h: number; failed_logins_24h: number; uploads_7d: number; signups_7d: number; active_users_24h: number; recent: Event[] }

const eventCols: Column<Event>[] = [
  { key: "at", header: "When", render: (r) => fmtDateTime(r.at) }, { key: "actor", header: "Who" }, { key: "action", header: "Action" },
  { key: "entity", header: "Entity", render: (r) => r.entity.slice(0, 40) }, { key: "ip", header: "IP", render: (r) => r.ip ?? "—" }, { key: "detail", header: "Detail" },
];

function StatusBadge({ s }: { s: string }) { return <Badge tone={TONE[s] ?? "neutral"}>{humanize(s)}</Badge>; }

function OverviewTab({ go }: { go: (t: Tab) => void }) {
  const { data, error, reload } = useApi<Overview>("/admin/overview");
  if (error) return <ErrorState error={error} retry={reload} />;
  if (!data) return <Loading />;
  const stat = (n: number | string, label: string, onClick?: () => void, alert = false) => {
    const inner = <><b>{n}</b><span>{label}</span></>;
    return onClick ? <button type="button" className={`stat ${alert ? "alert" : ""}`} onClick={onClick}>{inner}</button> : <div className={`stat ${alert ? "alert" : ""}`}>{inner}</div>;
  };
  return (
    <div className="stack">
      <div className="stat-grid">
        {stat(data.users.PENDING, "Awaiting approval", () => go("approvals"), data.users.PENDING > 0)}
        {stat(data.users.ACTIVE, "Active users", () => go("users"))}
        {stat(data.active_users_24h, "Active in last 24 h")}
        {stat(data.logins_24h, "Sign-ins (24 h)")}
        {stat(data.failed_logins_24h, "Failed sign-ins (24 h)", undefined, data.failed_logins_24h >= 10)}
        {stat(data.signups_7d, "Requests (7 d)")}
        {stat(data.uploads_7d, "Uploads (7 d)")}
        {stat(`${data.runs_7d.COMPLETED} / ${data.runs_7d.FAILED}`, "Analyses done / failed (7 d)", () => go("jobs"))}
      </div>
      <Card title="Latest activity" actions={<Button variant="ghost" onClick={() => go("activity")}>All activity</Button>}><DataTable columns={eventCols} rows={data.recent} caption="Latest activity" rowKey={(r: Event) => r.id} /></Card>
    </div>
  );
}

function Approvals({ onChange }: { onChange: () => void }) {
  const { data, error, reload } = useApi<UsersPage>("/admin/users", { status: "PENDING" });
  const [roles, setRoles] = useState<Record<string, string>>({});
  const [err, setErr] = useState<string | null>(null);
  const act = (u: AdminUser, action: "approve" | "reject") => api.post(`/admin/users/${u.id}/${action}`, action === "approve" ? { role: roles[u.id] ?? "analyst" } : {}).then(() => { reload(); onChange(); }).catch((x: ApiError) => setErr(x.message));
  if (error) return <ErrorState error={error} retry={reload} />;
  if (!data) return <Loading />;
  return (
    <div className="stack">
      {err && <p className="form-error" role="alert">{err}</p>}
      {data.items.length === 0 && <Card><EmptyState title="No requests waiting" hint="New sign-up requests appear here for your decision." /></Card>}
      {data.items.map((u) => (
        <Card key={u.id} title={u.full_name} actions={<StatusBadge s={u.status} />}>
          <div className="request">
            <dl className="kv"><dt>Email</dt><dd>{u.email}</dd><dt>Organization</dt><dd>{u.organization ?? "—"}</dd><dt>Requested</dt><dd>{fmtDateTime(u.created_at)}</dd></dl>
            {u.signup_reason && <blockquote>{u.signup_reason}</blockquote>}
            <div className="actions">
              <label htmlFor={`r-${u.id}`}>Role</label>
              <select id={`r-${u.id}`} value={roles[u.id] ?? "analyst"} onChange={(e) => setRoles({ ...roles, [u.id]: e.target.value })}>{ROLES.map((r) => <option key={r}>{r}</option>)}</select>
              <Button variant="primary" onClick={() => act(u, "approve")}>Approve</Button>
              <Button variant="danger" onClick={() => act(u, "reject")}>Reject</Button>
            </div>
          </div>
        </Card>
      ))}
    </div>
  );
}

function UserDrawer({ user, onClose }: { user: AdminUser | null; onClose: () => void }) {
  const { data } = useApi<Page<Event>>(user ? "/admin/audit" : null, { actor: user?.email, page_size: 30 });
  return (
    <Drawer open={!!user} onClose={onClose} title={user?.full_name ?? ""} wide>
      {user && (
        <div className="stack">
          <dl className="kv"><dt>Email</dt><dd>{user.email}</dd><dt>Organization</dt><dd>{user.organization ?? "—"}</dd><dt>Status</dt><dd><StatusBadge s={user.status} /></dd><dt>Role</dt><dd>{user.roles.join(", ") || "—"}</dd>
            <dt>Joined</dt><dd>{fmtDateTime(user.created_at)}</dd><dt>Last sign-in</dt><dd>{fmtDateTime(user.last_login_at)}</dd><dt>Cases / analyses</dt><dd>{user.n_cases} / {user.n_runs}</dd></dl>
          {user.signup_reason && <blockquote className="request">{user.signup_reason}</blockquote>}
          <h3>Recent activity</h3>
          {data ? <DataTable columns={eventCols.slice(0, 3).concat(eventCols.slice(4, 5))} rows={data.items} caption="User activity" rowKey={(r: Event) => r.id} /> : <Loading />}
        </div>
      )}
    </Drawer>
  );
}

function Users({ onChange }: { onChange: () => void }) {
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const dq = useDebounced(q);
  const { data, error, reload } = useApi<UsersPage>("/admin/users", { q: dq, status });
  const [sel, setSel] = useState<AdminUser | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [f, setF] = useState({ email: "", full_name: "", role: "analyst", password: "" });
  const run = (p: Promise<unknown>) => p.then(() => { setErr(null); reload(); onChange(); }).catch((x: ApiError) => setErr(x.message));
  const post = (u: AdminUser, a: string, role?: string) => run(api.post(`/admin/users/${u.id}/${a}`, role ? { role } : {}));
  async function create(e: FormEvent) { e.preventDefault(); await run(api.post("/admin/users", f).then(() => setF({ email: "", full_name: "", role: "analyst", password: "" }))); }
  const cols: Column<AdminUser>[] = [
    { key: "full_name", header: "Name", render: (u) => <><div>{u.full_name}</div><div className="muted">{u.email}</div></> }, { key: "organization", header: "Organization", render: (u) => u.organization ?? "—" },
    { key: "roles", header: "Role", render: (u) => u.status === "ACTIVE" ? <select aria-label={`Role of ${u.full_name}`} value={u.roles[0] ?? ""} onClick={(e) => e.stopPropagation()} onChange={(e) => run(api.patch(`/admin/users/${u.id}`, { role: e.target.value }))}>{ROLES.map((r) => <option key={r}>{r}</option>)}</select> : (u.roles.join(", ") || "—") },
    { key: "status", header: "Status", render: (u) => <StatusBadge s={u.status} /> }, { key: "n_cases", header: "Cases" }, { key: "n_runs", header: "Analyses" },
    { key: "last_activity_at", header: "Last active", render: (u) => fmtDateTime(u.last_activity_at) },
    { key: "id", header: "", render: (u) => <span onClick={(e) => e.stopPropagation()}>
      {u.status === "ACTIVE" && <Button onClick={() => post(u, "suspend")}>Suspend</Button>}
      {u.status === "SUSPENDED" && <Button onClick={() => post(u, "reactivate")}>Reactivate</Button>}
      {u.status === "PENDING" && <Button variant="primary" onClick={() => post(u, "approve", "analyst")}>Approve</Button>}
      {u.status === "REJECTED" && <Button onClick={() => post(u, "approve", "analyst")}>Approve</Button>}</span> },
  ];
  return (
    <div className="stack">
      <div className="filters">
        <input aria-label="Search users" placeholder="Search name, email, organization" value={q} onChange={(e) => setQ(e.target.value)} />
        <select aria-label="Filter by status" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All statuses</option>{["ACTIVE", "PENDING", "SUSPENDED", "REJECTED"].map((s) => <option key={s} value={s}>{humanize(s)}{data ? ` (${data.counts[s] ?? 0})` : ""}</option>)}</select>
      </div>
      {err && <p className="form-error" role="alert">{err}</p>}
      {error ? <ErrorState error={error} retry={reload} /> : !data ? <Loading /> : <Card title={`Users (${data.total})`}><DataTable columns={cols} rows={data.items} caption="Users" onRowClick={setSel} rowKey={(r: AdminUser) => r.id} /></Card>}
      <Card title="Create a user directly" id="cu"><form onSubmit={create} className="stack"><div className="two-col">
        <Field label="Email" htmlFor="u-e"><input id="u-e" type="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
        <Field label="Full name" htmlFor="u-n"><input id="u-n" required value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} /></Field>
        <Field label="Role" htmlFor="u-r"><select id="u-r" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>{ROLES.map((r) => <option key={r}>{r}</option>)}</select></Field>
        <Field label="Initial password" htmlFor="u-p" hint="At least 12 characters"><input id="u-p" type="password" minLength={12} required autoComplete="new-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field></div>
        <div><Button type="submit" variant="primary">Create user</Button></div></form></Card>
      <UserDrawer user={sel} onClose={() => setSel(null)} />
    </div>
  );
}

function Activity() {
  const [actor, setActor] = useState("");
  const [action, setAction] = useState("");
  const [page, setPage] = useState(1);
  const a = useDebounced(actor), b = useDebounced(action);
  const { data, error, reload } = useApi<Page<Event>>("/admin/audit", { actor: a, action: b, page, page_size: 25 });
  return (
    <div className="stack">
      <div className="filters">
        <input aria-label="Filter by user" placeholder="Filter by user email" value={actor} onChange={(e) => { setActor(e.target.value); setPage(1); }} />
        <input aria-label="Filter by action" placeholder="Filter by action, e.g. file.upload" value={action} onChange={(e) => { setAction(e.target.value); setPage(1); }} />
      </div>
      {error ? <ErrorState error={error} retry={reload} /> : !data ? <Loading /> : <Card title="Activity log (append-only)"><DataTable columns={eventCols} rows={data.items} caption="Activity log" rowKey={(r: Event) => r.id} /><Pagination page={data.page} pageSize={data.page_size} total={data.total} onPage={setPage} /></Card>}
    </div>
  );
}

function Jobs() {
  const { data, error, reload } = useApi<Page<any>>("/admin/jobs", { page_size: 100 });
  if (error) return <ErrorState error={error} retry={reload} />;
  if (!data) return <Loading />;
  const cols: Column<any>[] = [{ key: "case_code", header: "Case" }, { key: "status", header: "Status" }, { key: "stage", header: "Stage" }, { key: "attempts", header: "Attempts" }, { key: "created_at", header: "Created", render: (r) => fmtDateTime(r.created_at) }, { key: "error_code", header: "Error", render: (r) => r.error_code ?? "—" }];
  return <Card title="Analysis jobs"><DataTable columns={cols} rows={data.items} caption="Jobs" rowKey={(r: any) => r.id} /></Card>;
}

export default function AdminPage() {
  const { can } = useAuth();
  const [tab, setTab] = useState<Tab>("overview");
  const ov = useApi<Overview>(can("admin:users") ? "/admin/overview" : null);
  if (!can("admin:users")) return <><PageHeader title="Admin" /><EmptyState title="Administrators only" hint="You do not have access to this page." /></>;
  const pending = ov.data?.users.PENDING ?? 0;
  const tabs: [Tab, string][] = [["overview", "Overview"], ["approvals", pending ? `Approvals (${pending})` : "Approvals"], ["users", "Users"], ["activity", "Activity"], ["jobs", "Jobs"]];
  return (
    <>
      <PageHeader title="Admin" subtitle="Review access requests, manage users and see who is doing what." />
      <div className="tabs" role="tablist">{tabs.map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{l}</button>)}</div>
      {tab === "overview" && <OverviewTab go={setTab} />}
      {tab === "approvals" && <Approvals onChange={ov.reload} />}
      {tab === "users" && <Users onChange={ov.reload} />}
      {tab === "activity" && <Activity />}
      {tab === "jobs" && <Jobs />}
    </>
  );
}
