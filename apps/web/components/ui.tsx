"use client";
import { useEffect, useRef, type ButtonHTMLAttributes, type ReactNode } from "react";
import { Link } from "@/lib/nav";
import type { ApiError } from "@/lib/api";
import { humanize } from "@/lib/format";
import type { CandidateLevel, ReviewStatus, RunStatus, SourceStatus, StageStatus } from "@/lib/types";
import { Icon } from "./icons";

export type Tone = "neutral" | "blue" | "green" | "amber" | "red" | "purple";
export const Badge = ({ tone = "neutral", children, title }: { tone?: Tone; children: ReactNode; title?: string }) => <span className={`badge ${tone}`} title={title}>{children}</span>;
export const SyntheticTag = () => <Badge tone="purple" title="All data shown is fictional test data">Synthetic demo data</Badge>;

const LEVEL: Record<CandidateLevel, [string, Tone]> = {
  CANDIDATE_HIGH: ["High-priority candidate", "blue"], CANDIDATE: ["Candidate", "blue"], INSUFFICIENT_EVIDENCE: ["Insufficient evidence", "amber"],
  LOW_PRIORITY: ["Low priority", "neutral"], NOT_ASSESSED: ["Not assessed", "neutral"], FILTERED_TECHNICAL: ["Filtered (technical)", "red"],
};
export const LevelChip = ({ level }: { level: CandidateLevel }) => <Badge tone={LEVEL[level][1]}>{LEVEL[level][0]}</Badge>;
const RV: Record<ReviewStatus, [string, Tone]> = { PENDING_REVIEW: ["Pending review", "amber"], REVIEWED: ["Reviewed", "green"], NEEDS_MORE_EVIDENCE: ["Needs more evidence", "purple"], NOT_ASSESSED: ["Not assessed", "neutral"] };
export const ReviewChip = ({ status }: { status: ReviewStatus }) => <Badge tone={RV[status][1]}>{RV[status][0]}</Badge>;
const RUN: Record<string, Tone> = { COMPLETED: "green", SUCCEEDED: "green", RUNNING: "blue", QUEUED: "neutral", PENDING: "neutral", FAILED: "red", SKIPPED: "neutral" };
export const StatusChip = ({ status }: { status: RunStatus | StageStatus }) => <Badge tone={RUN[status] ?? "neutral"}>{humanize(status)}</Badge>;
const SRC: Record<SourceStatus, Tone> = { AVAILABLE: "green", STALE: "amber", UNAVAILABLE: "neutral", LICENSE_REQUIRED: "neutral", ASSEMBLY_MISMATCH: "red", ERROR: "red" };
export const SourceChip = ({ status }: { status: SourceStatus }) => <Badge tone={SRC[status] ?? "neutral"}>{humanize(status)}</Badge>;

export function Card({ title, actions, children, className = "", id }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; id?: string }) {
  return (
    <section className={`card ${className}`} aria-labelledby={title ? `${id ?? "card"}-t` : undefined}>
      {(title || actions) && <header className="card-head">{title && <h2 id={`${id ?? "card"}-t`} className="card-title">{title}</h2>}{actions}</header>}
      {children}
    </section>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="page-head">
      <div><h1>{title}</h1>{subtitle && <p className="muted">{subtitle}</p>}</div>
      {actions && <div className="page-actions">{actions}</div>}
    </div>
  );
}

export function Button({ variant = "default", children, ...rest }: { variant?: "default" | "primary" | "ghost" | "danger" } & ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button type="button" {...rest} className={`btn ${variant} ${rest.className ?? ""}`}>{children}</button>;
}
export const ButtonLink = ({ href, children, variant = "default" }: { href: string; children: ReactNode; variant?: "default" | "primary" | "ghost" }) => <Link href={href} className={`btn ${variant}`}>{children}</Link>;

export const Skeleton = ({ h = 16, w = "100%" }: { h?: number; w?: string | number }) => <div className="skeleton" style={{ height: h, width: w }} aria-hidden="true" />;
export const Loading = ({ label = "Loading" }: { label?: string }) => <div className="loading" role="status" aria-live="polite"><Skeleton h={14} w="40%" /><Skeleton h={14} /><Skeleton h={14} w="70%" /><span className="sr-only">{label}…</span></div>;

export function ErrorState({ error, retry }: { error: ApiError | null; retry?: () => void }) {
  if (!error) return null;
  return (
    <div className="state error" role="alert">
      <Icon name="alert" size={22} />
      <div><strong>{error.code === "DEMO_READ_ONLY" ? "Read-only demo" : "Something went wrong"}</strong><p>{error.message}{error.requestId ? ` (request ${error.requestId})` : ""}</p></div>
      {retry && <Button onClick={retry}>Try again</Button>}
    </div>
  );
}
export const EmptyState = ({ title, hint, action }: { title: string; hint?: string; action?: ReactNode }) => (
  <div className="state empty"><Icon name="info" size={22} /><div><strong>{title}</strong>{hint && <p>{hint}</p>}</div>{action}</div>
);

export function ResearchNotice({ text }: { text: string }) {
  return <div className="notice" role="note"><Icon name="info" size={16} /><span>{text}</span></div>;
}

export function Pagination({ page, pageSize, total, onPage }: { page: number; pageSize: number; total: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const from = total === 0 ? 0 : (page - 1) * pageSize + 1, to = Math.min(total, page * pageSize);
  return (
    <nav className="pager" aria-label="Pagination">
      <span className="muted">{from}–{to} of {total}</span>
      <Button disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Previous page">Previous</Button>
      <span aria-current="page">Page {page} of {pages}</span>
      <Button disabled={page >= pages} onClick={() => onPage(page + 1)} aria-label="Next page">Next</Button>
    </nav>
  );
}

export interface Column<T> { key: string; header: string; render?: (row: T) => ReactNode; sortable?: boolean; align?: "left" | "right"; className?: string }
export function DataTable<T extends object>({ columns, rows, caption, sort, order, onSort, onRowClick, empty, rowKey }: {
  columns: Column<T>[]; rows: T[]; caption: string; sort?: string; order?: "asc" | "desc"; onSort?: (key: string) => void; onRowClick?: (r: T) => void; empty?: ReactNode; rowKey?: (r: T, i: number) => string;
}) {
  if (!rows.length) return <>{empty ?? <EmptyState title="Nothing to show" />}</>;
  return (
    <div className="table-wrap" tabIndex={0} role="region" aria-label={`${caption} (scrollable)`}>
      <table className="table">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.key} scope="col" className={c.align === "right" ? "r" : ""} aria-sort={sort === c.key ? (order === "desc" ? "descending" : "ascending") : undefined}>
                {c.sortable && onSort ? <button type="button" className="th-btn" onClick={() => onSort(c.key)}>{c.header}{sort === c.key && <Icon name={order === "desc" ? "down" : "up"} size={12} />}</button> : c.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={rowKey ? rowKey(r, i) : String((r as { id?: string }).id ?? i)} className={onRowClick ? "clickable" : ""} onClick={onRowClick ? () => onRowClick(r) : undefined}>
              {columns.map((c) => <td key={c.key} className={`${c.align === "right" ? "r" : ""} ${c.className ?? ""}`}>{c.render ? c.render(r) : String((r as any)[c.key] ?? "—")}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Field({ label, children, hint, htmlFor }: { label: string; children: ReactNode; hint?: string; htmlFor: string }) {
  return <div className="field"><label htmlFor={htmlFor}>{label}</label>{children}{hint && <small className="muted">{hint}</small>}</div>;
}

/** Accessible modal side drawer: Esc closes, focus moves in and is restored. */
export function Drawer({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: string; children: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const prev = document.activeElement as HTMLElement | null;
    ref.current?.focus();
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("keydown", key); prev?.focus?.(); };
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="drawer-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className={`drawer ${wide ? "wide" : ""}`} role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} ref={ref}>
        <header className="drawer-head"><h2>{title}</h2><button type="button" className="icon-btn" onClick={onClose} aria-label="Close panel"><Icon name="x" /></button></header>
        <div className="drawer-body">{children}</div>
      </div>
    </div>
  );
}
