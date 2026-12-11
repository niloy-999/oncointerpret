"use client";
import { useState, type ReactNode } from "react";
import { api } from "@/lib/api";
import { deltaLabel, fmtAf, fmtDuration, fmtNumber, fmtPct, humanize } from "@/lib/format";
import { Link } from "@/lib/nav";
import type { BiomarkerItem, DashboardSummary, SourceBadge } from "@/lib/types";
import { AreaChart, RingGauge, Sparkline, type GaugeTone } from "./charts";
import { Icon, type IconName } from "./icons";
import { Badge, Button, Card, EmptyState, LevelChip, ReviewChip, SyntheticTag } from "./ui";

function Delta({ d, good, suffix = "vs prior period" }: { d: ReturnType<typeof deltaLabel>; good: "up" | "down"; suffix?: string }) {
  if (d.dir === "none") return <div className="stat-delta flat"><span className="muted small">No prior period yet</span></div>;
  const cls = d.dir === "flat" ? "flat" : d.dir === good ? "up" : "down";
  return (
    <div className={`stat-delta ${cls}`}>
      <span className="d-main">{d.dir === "up" && <Icon name="up" size={14} />}{d.dir === "down" && <Icon name="down" size={14} />}{d.text}</span>
      <span className="muted small d-sub">{suffix}</span>
    </div>
  );
}

function StatCard({ icon, tint, value, label, sub, spark, sparkColor, children }: { icon: IconName; tint: string; value: string; label: string; sub?: ReactNode; spark?: number[]; sparkColor?: string; children?: ReactNode }) {
  return (
    <div className="stat">
      <span className={`stat-icon ${tint}`}><Icon name={icon} size={28} /></span>
      <div className="stat-main">
        <div className="stat-num">{value}</div>
        <div className="stat-label">{label}</div>
        {sub}
      </div>
      {spark && <div className="stat-spark"><Sparkline values={spark} color={sparkColor ?? "var(--blue)"} /></div>}
      {children}
    </div>
  );
}

const SRC_DOT: Record<string, string> = { AVAILABLE: "ok", STALE: "warn", ERROR: "bad", ASSEMBLY_MISMATCH: "bad" };
function SourceDots({ items }: { items: SourceBadge[] }) {
  const palette = ["#7c8cf8", "#a78bfa", "#f472b6", "#2dd4bf", "#60a5fa", "#94a3b8"];
  return (
    <ul className="dots" aria-label="Evidence sources">
      {items.map((s, i) => (
        <li key={s.name} title={`${s.name}: ${humanize(s.status)}${s.synthetic ? " (synthetic fixture)" : ""}`} className={SRC_DOT[s.status] ? "" : "off"} style={SRC_DOT[s.status] ? { background: palette[i % palette.length] } : undefined}>
          <span className="sr-only">{s.name}: {humanize(s.status)}</span>
        </li>
      ))}
    </ul>
  );
}

export function StatsRow({ s }: { s: DashboardSummary }) {
  const t = s.totals;
  const daily = s.series.analyses, ok = s.series.successful;
  return (
    <div className="stats-grid">
      <StatCard icon="dna" tint="blue" value={fmtNumber(t.analyses.value)} label="Total Analyses" spark={daily} sparkColor="var(--blue)"
        sub={<Delta d={deltaLabel(t.analyses.delta_pct)} good="up" suffix={`vs prior ${s.window_days} d`} />} />
      <StatCard icon="check" tint="green" value={fmtPct(t.success_rate.value, 0)} label="Success Rate" spark={ok} sparkColor="var(--green)"
        sub={<div className="stat-delta flat"><span className="muted small">{t.success_rate.completed} of {t.success_rate.denominator} finished runs</span></div>} />
      <StatCard icon="clock" tint="purple" value={fmtDuration(t.avg_runtime_seconds.value)} label="Avg. Runtime" spark={daily.map((_, i) => (i === daily.length - 1 ? 1 : 0.4))} sparkColor="var(--purple)"
        sub={<Delta d={deltaLabel(t.avg_runtime_seconds.delta_pct)} good="down" suffix={`vs prior ${s.window_days} d`} />} />
      <StatCard icon="database" tint="blue sq" value={`${t.sources.available}/${t.sources.configured}`} label="Sources available" sub={<SourceDots items={t.sources.items} />} />
    </div>
  );
}

export function AnalysisOverview({ s, days, onDays }: { s: DashboardSummary; days: number; onDays: (d: number) => void }) {
  return (
    <Card id="overview" title="Analysis Overview" className="overview" actions={
      <label className="select-wrap"><span className="sr-only">Time range</span>
        <select value={days} onChange={(e) => onDays(Number(e.target.value))} aria-label="Time range">
          <option value={7}>Last 7 Days</option><option value={30}>Last 30 Days</option><option value={90}>Last 90 Days</option>
        </select><Icon name="chevron" size={16} />
      </label>}>
      <div className="legend" aria-hidden="true"><span><i style={{ background: "var(--blue)" }} />Analyses</span><span><i style={{ background: "var(--green)" }} />Successful</span></div>
      <AreaChart title={`Analyses per day over the last ${days} days, ${s.totals.analyses.value} total`} labels={s.series.labels}
        series={[{ name: "Analyses", color: "#3b9cff", values: s.series.analyses }, { name: "Successful", color: "#22c58b", values: s.series.successful }]} />
      <p className="chart-note muted small">Runs created per day (UTC), all projects you can access. Successful = completed without error.</p>
    </Card>
  );
}

function gaugeFor(b: BiomarkerItem | undefined, kind: "TMB" | "MSI" | "HRD"): { display: string; fraction: number | null; tone: GaugeTone; sub: string; aria: string } {
  const tone: GaugeTone = kind === "TMB" ? "green" : kind === "MSI" ? "red" : "amber";
  if (!b) return { display: "N/A", fraction: null, tone, sub: "No analysis", aria: `${kind}: no completed analysis` };
  if (b.status === "AVAILABLE" && b.value !== null) {
    if (kind === "TMB") {
      const rt = b.details?.reference_threshold;
      return { display: b.value.toFixed(1), fraction: Math.min(1, b.value / 40), tone, sub: rt ? `${rt.relation === "at_or_above" ? "At/above" : "Below"} ${rt.value} ${rt.unit}` : "mut/Mb (scale 0–40)", aria: `TMB ${b.value.toFixed(1)} mutations per megabase` };
    }
    return { display: b.value.toFixed(1), fraction: b.details?.threshold ? Math.min(1, b.value / (2 * b.details.threshold)) : null, tone, sub: `${b.details?.category ?? ""} (imported)`, aria: `${kind} ${b.value}` };
  }
  const word = b.status === "NOT_COMPUTABLE" ? "Not computable" : b.status === "FAILED" ? "Import failed" : "Not available";
  return { display: b.status === "NOT_COMPUTABLE" ? "n/c" : "N/A", fraction: null, tone, sub: word, aria: `${kind}: ${word}. ${b.reason ?? ""}` };
}

export function KeyBiomarkers({ s }: { s: DashboardSummary }) {
  const bm = s.biomarkers;
  const by = (t: string) => bm?.items.find((i) => i.biomarker_type === t);
  const tmb = by("TMB");
  const g = [gaugeFor(tmb, "TMB"), gaugeFor(by("MSI"), "MSI"), gaugeFor(by("HRD"), "HRD")];
  const labels = [["TMB", "Tumor mutational burden"], ["MSI", "Microsatellite instability"], ["HRD", "HR deficiency"]];
  const palette = ["var(--blue)", "var(--green)", "var(--purple)"];
  return (
    <Card id="bio" title="Key Biomarkers" className="biomarkers" actions={bm ? <Link href={`/biomarkers?analysis=${bm.analysis_id}`} className="link-sm">View Details <Icon name="right" size={14} /></Link> : undefined}>
      {bm ? (
        <>
          <div className="gauges">{g.map((x, i) => <RingGauge key={labels[i][0]} display={x.display} fraction={x.fraction} tone={x.tone} label={labels[i][0]} sub={x.sub} ariaLabel={x.aria} />)}</div>
          <p className="bio-note muted small">Case {bm.case_code}. {tmb && tmb.status !== "AVAILABLE" && tmb.reason ? `TMB: ${tmb.reason}` : "Values come from the latest completed analysis."}</p>
        </>
      ) : <EmptyState title="No completed analysis yet" hint="Biomarker states appear after your first analysis finishes." />}
      <div className="genes">
        <h3>Top mutated genes</h3>
        {s.top_genes.items.length === 0 ? <p className="muted small">No passing variants in completed analyses.</p> : (
          <ul>
            {s.top_genes.items.map((g2, i) => (
              <li key={g2.gene}>
                <span className="gene-name">{g2.gene}</span>
                <span className="gene-pct" title={`${g2.n_analyses} of ${s.top_genes.denominator} analyses`}>{fmtNumber(g2.pct, 1)}%</span>
                <span className="bar" role="img" aria-label={`${g2.gene} in ${g2.n_analyses} of ${s.top_genes.denominator} completed analyses`}><span style={{ width: `${Math.max(2, g2.pct)}%`, background: palette[i % 3] }} /></span>
              </li>
            ))}
          </ul>
        )}
        <p className="muted small">{s.top_genes.scope}</p>
      </div>
    </Card>
  );
}

export function VariantSummary({ s }: { s: DashboardSummary }) {
  const c = s.top_candidate;
  if (!c) return <Card id="vis" title="Variant Interpretation Summary"><EmptyState title="No candidate variants yet" hint="The highest-ranked automated candidate appears after an analysis completes." /></Card>;
  const ev = c.evidence;
  return (
    <Card id="vis" title="Variant Interpretation Summary" className="vis" actions={c.synthetic ? <SyntheticTag /> : undefined}>
      <div className="vis-body">
        <div className="vis-left">
          <div className="vis-head">
            <span className="vis-icon"><Icon name="dna" size={26} /></span>
            <div><div className="vis-title">Top candidate for review</div><div className="muted small">Automated prioritization · <LevelChip level={c.candidate_level} />{c.tier_hint ? <> · tier hint {c.tier_hint}</> : null}</div></div>
          </div>
          <dl className="kv">
            <dt>Gene</dt><dd>{c.gene_symbol ?? "—"}</dd>
            <dt>Variant</dt><dd>{c.hgvs_c ?? "—"}{c.hgvs_p ? ` (${c.hgvs_p})` : ""}</dd>
            <dt>Evidence</dt>
            <dd className="chips">
              {ev.clinvar ? <Badge tone="green" title={ev.clinvar.review_status ?? undefined}>ClinVar: {ev.clinvar.assertion}</Badge> : <Badge>ClinVar: none</Badge>}
              {ev.civic ? <Badge tone="purple">CIViC: {ev.civic.best_level ? `Level ${ev.civic.best_level}` : `${ev.civic.n} records`}</Badge> : <Badge>CIViC: none</Badge>}
              {ev.gnomad && ev.gnomad.af !== null ? <Badge tone="blue">gnomAD AF {fmtAf(ev.gnomad.af)}</Badge> : <Badge>gnomAD: not found</Badge>}
            </dd>
            <dt>Therapeutic evidence</dt>
            <dd>{c.therapeutic.n_records ? `${c.therapeutic.n_records} source record(s), levels ${c.therapeutic.levels.join(", ")}${c.therapeutic.therapies.length ? ` · ${c.therapeutic.therapies.join(", ")}` : ""}` : "None in available sources"}</dd>
            <dt>Review</dt><dd><ReviewChip status={c.review_status} /></dd>
          </dl>
        </div>
        <aside className="vis-right" aria-label="Evidence summary">
          <h3>Evidence summary</h3>
          <ul className="reasons">{c.reasons.filter((r) => r.points !== 0 || r.rule_id.startsWith("R-CV")).slice(0, 4).map((r) => <li key={r.rule_id + r.text}>{r.text}</li>)}</ul>
          <p className="muted small">{c.notice} Therapies listed are research information, not treatment recommendations.</p>
          <Link href={`/variants/${c.sample_variant_id}`} className="btn outline">View full details <Icon name="right" size={14} /></Link>
        </aside>
      </div>
    </Card>
  );
}

export function SampleReport({ s }: { s: DashboardSummary }) {
  const r = s.latest_report;
  const [err, setErr] = useState<string | null>(null);
  return (
    <Card id="rep" title="Latest report" className="report" actions={r ? <Button className="pill" onClick={() => api.download(`/reports/${r.id}/download`, r.filename).catch((e) => setErr(e.message))}>Download {r.format.toUpperCase()}</Button> : undefined}>
      {!r ? <EmptyState title="No report generated yet" hint="Open a completed analysis and choose Generate report." /> : (
        <div className="report-body">
          <div className="doc" aria-hidden="true"><div className="doc-title">OncoInterpret</div><div className="doc-sub">Analysis Report</div><i /><i /><i className="short" /><i /><span className="doc-dna"><Icon name="dna" size={72} strokeWidth={1.2} /></span></div>
          <div>
            <div className="report-name">OncoInterpret</div>
            <div className="muted small">Analysis Report · {r.filename}</div>
            <ul className="checklist">{r.sections.map((x) => <li key={x.label} className={x.included ? "" : "off"}><span className="tick"><Icon name={x.included ? "check" : "x"} size={14} strokeWidth={2.4} /></span>{x.label}</li>)}</ul>
            {err && <p className="muted small" role="alert">{err}</p>}
          </div>
        </div>
      )}
    </Card>
  );
}
