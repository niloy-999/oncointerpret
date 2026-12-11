"use client";
import { useEffect, useState } from "react";
import { Badge, Button, ButtonLink, Card, EmptyState, ErrorState, Loading, PageHeader, SourceChip, StatusChip, SyntheticTag } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtBytes, fmtDateTime, fmtDuration, humanize } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { useParams, useRouter } from "@/lib/nav";
import type { AnalysisDetail, ReportRow } from "@/lib/types";

export default function AnalysisPage() {
  const { id } = useParams() as { id: string };
  const { data: a, error, loading, reload } = useApi<AnalysisDetail>(`/analyses/${id}`);
  const { can } = useAuth();
  const router = useRouter();
  const [msg, setMsg] = useState<string | null>(null);
  const active = a?.status === "RUNNING" || a?.status === "QUEUED";
  useEffect(() => { if (!active) return; const t = setInterval(reload, 2000); return () => clearInterval(t); }, [active, reload]);
  async function act(fn: () => Promise<unknown>, ok: string) { setMsg(null); try { await fn(); setMsg(ok); reload(); } catch (e) { setMsg(e instanceof ApiError ? e.message : "Action failed"); } }
  if (loading && !a) return <Loading />;
  if (error) return <ErrorState error={error} retry={reload} />;
  if (!a) return null;
  const s = a.summary as Record<string, any> | null;
  return (
    <>
      <PageHeader title={`${a.case_code} · ${a.sample_code}`} subtitle={<>Run {a.id} {a.synthetic && <SyntheticTag />}</>} actions={
        <>
          {a.status === "COMPLETED" && <><ButtonLink href={`/variants?analysis=${a.id}`}>View variants</ButtonLink><ButtonLink href={`/biomarkers?analysis=${a.id}`}>Biomarkers</ButtonLink>
            {can("report:generate") && <Button variant="primary" onClick={() => act(() => api.post<ReportRow[]>(`/analyses/${a.id}/reports`, { formats: ["json", "csv", "tsv", "html", "pdf"] }), "Report generated. Find it under Reports.")}>Generate report</Button>}</>}
          {a.status === "FAILED" && can("analysis:run") && <Button variant="primary" onClick={() => act(() => api.post(`/analyses/${a.id}/retry`), "Retry queued: completed stages are reused.")}>Retry from failed stage</Button>}
        </>} />
      {msg && <p className="notice" role="status">{msg}</p>}
      {a.error && <div className="state error" role="alert"><div><strong>Run failed: {a.error.code}</strong><p>{a.error.message}</p></div></div>}
      <div className="stack" style={{ marginTop: 16 }}>
        <Card title="Pipeline stages" id="stages">
          <ol className="timeline">
            {a.stages.map((st) => (
              <li key={st.name}><span><b>{humanize(st.name)}</b>{st.attempt > 1 ? <span className="muted small"> · attempt {st.attempt}</span> : null}</span><StatusChip status={st.status} />
                <span className="muted small">{st.tool ? `${st.tool} ${st.tool_version}` : ""}{st.duration_seconds !== null ? ` · ${fmtDuration(st.duration_seconds)}` : ""}{st.reused ? " · reused from checkpoint" : ""}{st.error ? ` · ${st.error.code}` : ""}</span></li>
            ))}
          </ol>
        </Card>
        {a.validation && (
          <Card title={`VCF validation: ${humanize(a.validation.status)}`} id="val">
            {a.validation.issues.length === 0 ? <p className="muted">No issues. {a.validation.n_records} records checked.</p> : (
              <div className="table-wrap"><table className="table"><caption className="sr-only">Validation issues</caption><thead><tr><th>Severity</th><th>Code</th><th>Line</th><th>Message</th></tr></thead>
                <tbody>{a.validation.issues.map((i, k) => <tr key={k}><td><Badge tone={i.severity === "ERROR" ? "red" : i.severity === "WARNING" ? "amber" : "neutral"}>{i.severity}</Badge></td><td className="mono">{i.code}</td><td>{i.line ?? "—"}</td><td>{i.message}</td></tr>)}</tbody></table></div>
            )}
          </Card>
        )}
        {s && (
          <Card title="Result summary" id="sum">
            <dl className="kv">
              <dt>Variants</dt><dd>{s.n_variants} total · {s.by_filter_status?.PASS ?? 0} passed QC · {s.by_filter_status?.FILTERED ?? 0} filtered (kept) · {s.n_skipped} unsupported alleles skipped</dd>
              <dt>Candidate levels</dt><dd className="chips">{Object.entries(s.by_candidate_level ?? {}).map(([k, v]) => <Badge key={k}>{humanize(k)}: {String(v)}</Badge>)}</dd>
              <dt>With evidence</dt><dd>{s.n_with_any_evidence} of {s.n_variants} variants have at least one source record</dd>
            </dl>
          </Card>
        )}
        <Card title="Evidence sources used" id="src">
          {a.sources.length === 0 ? <EmptyState title="No source information" /> : (
            <div className="table-wrap"><table className="table"><caption className="sr-only">Sources</caption><thead><tr><th>Source</th><th>Status</th><th>Release</th><th>Retrieved</th><th>Assembly</th><th>Note</th></tr></thead>
              <tbody>{a.sources.map((x: any) => <tr key={x.name}><td>{x.name}{x.synthetic && <> <SyntheticTag /></>}</td><td><SourceChip status={x.status} /></td><td>{x.release_version ?? "—"}</td><td>{x.retrieved_at?.slice(0, 10) ?? "—"}</td><td>{x.assembly ?? "—"}</td><td className="muted small">{x.reason ?? ""}</td></tr>)}</tbody></table></div>
          )}
        </Card>
        <Card title="Provenance" id="prov">
          <dl className="kv">
            <dt>Pipeline / profile</dt><dd>{a.pipeline_version} · {a.profile_name}</dd><dt>Reference build</dt><dd>{a.reference_build}</dd>
            <dt>Input file</dt><dd>{a.input ? `${a.input.filename} · ${fmtBytes(a.input.size_bytes)}` : "—"}<div className="mono muted small">{a.input?.sha256}</div></dd>
            <dt>Config snapshot</dt><dd className="mono">{a.config_snapshot_sha256 ?? "—"}</dd><dt>Created / finished</dt><dd>{fmtDateTime(a.created_at)} → {fmtDateTime(a.finished_at)}</dd>
          </dl>
        </Card>
        <Card title="Limitations" id="lim"><ul className="reasons">{a.limitations.map((l, i) => <li key={i}>{l}</li>)}</ul></Card>
      </div>
      <div style={{ marginTop: 16 }}><Button variant="ghost" onClick={() => router.push("/analyses")}>Back to history</Button></div>
    </>
  );
}
