"use client";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { AuthProvider, useAuth } from "@/lib/auth";
import { useApi, useDebounced, useTheme } from "@/lib/hooks";
import { Link, usePathname, useRouter } from "@/lib/nav";
import type { DashboardSummary, SearchResults } from "@/lib/types";
import { Icon, type IconName } from "./icons";
import { Loading } from "./ui";
import { DEMO_STATIC } from "@/lib/api";

const PUBLIC_PATHS = ["/login", "/signup"];

const NAV: { href: string; label: string; icon: IconName; perm?: string }[] = [
  { href: "/", label: "Dashboard", icon: "home" },
  { href: "/new-analysis", label: "New Analysis", icon: "plus", perm: "analysis:run" },
  { href: "/analyses", label: "Analysis History", icon: "history" },
  { href: "/cases", label: "Cases", icon: "folder" },
  { href: "/variants", label: "Variants", icon: "dna" },
  { href: "/evidence", label: "Knowledge Base", icon: "box" },
  { href: "/review", label: "Review", icon: "shield" },
  { href: "/reports", label: "Reports", icon: "file" },
  { href: "/admin", label: "Admin", icon: "database", perm: "admin:users" },
  { href: "/settings", label: "Settings", icon: "gear" },
];

export function Brand() {
  return (
    <div className="brand">
      <span className="brand-logo"><Icon name="dna" size={36} strokeWidth={1.6} /></span>
      <div><div className="brand-name">OncoInterpret</div><div className="brand-tag">Precision Genomics. Smarter Decisions.</div></div>
    </div>
  );
}

function initials(name: string): string {
  return name.split(/\s+/).filter(Boolean).map((p) => p[0]).slice(0, 2).join("").toUpperCase() || "?";
}

function Sidebar({ open, onClose }: { open: boolean; onClose: () => void }) {
  const path = usePathname() ?? "/";
  const { user, info, logout, can } = useAuth();
  const router = useRouter();
  const isAdmin = can("admin:users") && !DEMO_STATIC;
  const { data: ov } = useApi<{ users: { PENDING: number } }>(isAdmin ? "/admin/overview" : null);
  const pending = ov?.users.PENDING ?? 0;
  return (
    <>
      {open && <div className="scrim" onClick={onClose} aria-hidden="true" />}
      <aside className={`sidebar ${open ? "open" : ""}`} aria-label="Primary">
        <Brand />
        <nav className="nav" aria-label="Main navigation">
          {NAV.filter((n) => (!n.perm || can(n.perm)) && !(DEMO_STATIC && n.href === "/admin")).map((n) => {
            const active = n.href === "/" ? path === "/" : path === n.href || path.startsWith(n.href + "/");
            return <Link key={n.href} href={n.href} className={`nav-item ${active ? "active" : ""}`} aria-current={active ? "page" : undefined} onClick={onClose}><Icon name={n.icon} size={22} /><span>{n.label}</span>{n.href === "/admin" && pending > 0 && <span className="nav-count" aria-label={`${pending} pending approvals`}>{pending}</span>}</Link>;
          })}
        </nav>
        <div className="side-bottom">
          <div className="org-card"><span className="org-ic"><Icon name="dna" size={26} /></span><div><div className="org-name">{info?.org_name ?? "Your organization"}</div><div className="org-tag">{info?.org_tagline ?? ""}</div></div></div>
          <div className="user-row"><span className="avatar" aria-hidden="true">{initials(user?.full_name ?? "")}</span><div><div className="user-name">{user?.full_name}</div><div className="user-title">{user?.title ?? user?.roles.join(", ")}</div></div></div>
          <button type="button" className="logout" onClick={() => { logout(); router.replace("/login"); }}><Icon name="logout" size={22} /><span>Logout</span></button>
        </div>
      </aside>
    </>
  );
}

function SearchBox() {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const dq = useDebounced(q.trim(), 250);
  const ref = useRef<HTMLInputElement>(null);
  const { data } = useApi<SearchResults>(dq.length >= 2 ? "/search" : null, { q: dq });
  const router = useRouter();
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); ref.current?.focus(); } };
    document.addEventListener("keydown", k);
    return () => document.removeEventListener("keydown", k);
  }, []);
  const go = (href: string) => { setOpen(false); setQ(""); router.push(href); };
  const empty = data && !data.genes.length && !data.variants.length && !data.cases.length;
  return (
    <div className="searchbox" role="search">
      <Icon name="search" size={20} />
      <input ref={ref} value={q} onChange={(e) => { setQ(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 150)}
        placeholder="Search genes, variants, or diseases..." aria-label="Search genes, variants, cases" autoComplete="off" />
      <kbd aria-hidden="true">⌘ K</kbd>
      {open && dq.length >= 2 && (
        <div className="search-pop" role="listbox" aria-label="Search results">
          {empty && <div className="muted pad">No matches in your accessible data.</div>}
          {data?.genes.map((g) => <button key={g.gene} type="button" role="option" aria-selected="false" onMouseDown={() => go(`/variants?q=${encodeURIComponent(g.gene)}`)}><b>{g.gene}</b><span>{g.n_variants} variants</span></button>)}
          {data?.variants.slice(0, 6).map((v) => <button key={v.id} type="button" role="option" aria-selected="false" onMouseDown={() => go(`/variants/${v.id}`)}><b>{v.gene_symbol} {v.hgvs_c ?? v.key}</b><span>{v.case_code}</span></button>)}
          {data?.cases.slice(0, 5).map((c) => <button key={c.id} type="button" role="option" aria-selected="false" onMouseDown={() => go(`/cases/${c.id}`)}><b>{c.case_code}</b><span>{c.tumor_type ?? ""}</span></button>)}
        </div>
      )}
    </div>
  );
}

function Bell() {
  const [open, setOpen] = useState(false);
  const { data } = useApi<DashboardSummary>("/dashboard/summary");
  const alerts = data?.alerts ?? [];
  return (
    <div className="bell-wrap">
      <button type="button" className="icon-btn bell" aria-label={`Notifications (${alerts.length})`} aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <Icon name="bell" size={24} />{alerts.length > 0 && <span className="bell-badge">{alerts.length}</span>}
      </button>
      {open && (
        <div className="pop" role="dialog" aria-label="Notifications">
          {alerts.length === 0 && <div className="muted pad">No notifications.</div>}
          {alerts.map((a, i) => <Link key={i} href={a.href ?? "#"} className={`alert-item ${a.level}`} onClick={() => setOpen(false)}><Icon name={a.level === "info" ? "info" : "alert"} size={16} />{a.message}</Link>)}
        </div>
      )}
    </div>
  );
}

export function ThemeToggle() {
  const [theme, setTheme] = useTheme();
  return (
    <div className="theme-toggle" role="radiogroup" aria-label="Color theme">
      <button type="button" role="radio" aria-checked={theme === "light"} aria-label="Light theme" className={theme === "light" ? "on" : ""} onClick={() => setTheme("light")}><Icon name="sun" size={18} /></button>
      <button type="button" role="radio" aria-checked={theme === "dark"} aria-label="Dark theme" className={theme === "dark" ? "on" : ""} onClick={() => setTheme("dark")}><Icon name="moon" size={18} /></button>
    </div>
  );
}

function Gate({ children }: { children: ReactNode }) {
  const { user, ready, info } = useAuth();
  const path = usePathname() ?? "/";
  const router = useRouter();
  const [navOpen, setNavOpen] = useState(false);
  useEffect(() => { if (ready && !user && !PUBLIC_PATHS.includes(path)) router.replace("/login"); }, [ready, user, path, router]);
  useEffect(() => { setNavOpen(false); }, [path]);
  if (PUBLIC_PATHS.includes(path)) return <>{children}</>;
  if (!ready || !user) return <div className="boot"><Loading label="Starting" /></div>;
  return (
    <div className="app">
      <a href="#main" className="skip">Skip to content</a>
      <Sidebar open={navOpen} onClose={() => setNavOpen(false)} />
      <div className="main">
        <header className="topbar">
          <button type="button" className="icon-btn menu-btn" aria-label="Open navigation" onClick={() => setNavOpen(true)}><Icon name="menu" size={24} /></button>
          <SearchBox />
          <div className="top-right"><Bell /><ThemeToggle /></div>
        </header>
        <main id="main" className="content">{children}</main>
      </div>
    </div>
  );
}

export function AppFrame({ children }: { children: ReactNode }) {
  return <AuthProvider><Gate>{children}</Gate></AuthProvider>;
}
