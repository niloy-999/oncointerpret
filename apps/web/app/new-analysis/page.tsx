"use client";
import { Suspense, useState } from "react";
import { Badge, Button, Card, EmptyState, ErrorState, Field, Loading, PageHeader } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { fmtBytes, humanize } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { useRouter, useSearchParams } from "@/lib/nav";
import type { AnalysisRow, CaseDetail, CaseRow, Page } from "@/lib/types";

interface FileRec { id: string; filename: string; size_bytes: number; sha256: string }
interface Val { status: string; issues: { code: string; severity: string; message: string; line: number | null }[]; n_records: number }
interface Opt { id: string; name: string; assembly?: string; kind?: string; version?: string }
const STEPS = ["Sample", "VCF file", "Validate", "Configure & run"];

function Wizard() {
  const sp = useSearchParams();
  const router = useRouter();
  const [step, setStep] = useState(0);
  const [caseId, setCaseId] = useState(sp.get("case") ?? "");
  const [sampleId, setSampleId] = useState(sp.get("sample") ?? "");
  const [file, setFile] = useState<FileRec | null>(null);
  const [val, setVal] = useState<Val | null>(null);
  const [profile, setProfile] = useState("");
  const [refId, setRefId] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const { data: cases } = useApi<Page<CaseRow>>("/cases", { page_size: 100 });
  const { data: kase } = useApi<CaseDetail>(caseId ? `/cases/${caseId}` : null);
  const { data: profiles } = useApi<Page<Opt>>("/pipeline-profiles");
  const { data: refs } = useApi<Page<Opt>>("/reference-datasets");
  const sample = kase?.samples.find((s) => s.id === sampleId);
  const genomes = refs?.items.filter((r) => r.kind === "REFERENCE_GENOME" && (!sample || r.assembly === sample.reference_build)) ?? [];
  const guard = async (fn: () => Promise<void>) => { setBusy(true); setErr(null); try { await fn(); } catch (e) { setErr(e instanceof ApiError ? e.message : "Something went wrong"); } finally { setBusy(false); } };
  const upload = (f: File) => guard(async () => { const fd = new FormData(); fd.append("file", f); setFile(await api.upload<FileRec>(`/samples/${sampleId}/files`, fd)); setStep(2); });
  const validate = () => guard(async () => { if (!file) return; setVal(await api.post<Val>(`/files/${file.id}/validate`, { reference_dataset_id: refId || genomes[0]?.id })); });
  const run = () => guard(async () => { const a = await api.post<AnalysisRow>(`/samples/${sampleId}/analyses`, { file_id: file?.id, profile_id: profile || profiles?.items[0]?.id, reference_dataset_id: refId || genomes[0]?.id }); router.push(`/analyses/${a.id}`); });
  return (
    <>
      <PageHeader title="New Analysis" subtitle="Upload a VCF, validate it against the reference, then run the pipeline." />
      <ol className="steps" aria-label="Progress">{STEPS.map((s, i) => <li key={s} className={i === step ? "on" : i < step ? "done" : ""} aria-current={i === step ? "step" : undefined}>{i + 1}. {s}</li>)}</ol>
      {err && <ErrorState error={new ApiError(0, "ERROR", err)} />}
      <Card>
        {step === 0 && (
          <div className="stack">
            <div className="two-col">
              <Field label="Case" htmlFor="w-c"><select id="w-c" value={caseId} onChange={(e) => { setCaseId(e.target.value); setSampleId(""); }}><option value="">Select a case…</option>{cases?.items.map((c) => <option key={c.id} value={c.id}>{c.case_code}</option>)}</select></Field>
              <Field label="Sample" htmlFor="w-s"><select id="w-s" value={sampleId} onChange={(e) => setSampleId(e.target.value)} disabled={!kase}><option value="">Select a sample…</option>{kase?.samples.map((s) => <option key={s.id} value={s.id}>{s.sample_code} ({s.sample_type})</option>)}</select></Field>
            </div>
            {sample && <p className="muted small">Build {sample.reference_build} · callable bases {sample.callable_bases ?? "not defined (TMB will be not computable)"} · matched normal {sample.normal_sample ?? "none"}</p>}
            {!cases?.items.length && <EmptyState title="No cases yet" hint="Create a case and add a sample first." />}
            <div><Button variant="primary" disabled={!sampleId} onClick={() => setStep(1)}>Continue</Button></div>
          </div>
        )}
        {step === 1 && (
          <div className="stack">
            <div className="drop"><p><b>Choose a VCF</b> (.vcf or .vcf.gz). Files are checked by content, not by name; do not upload data with direct patient identifiers.</p>
              <input type="file" aria-label="VCF file" accept=".vcf,.gz,.vcf.gz" disabled={busy} onChange={(e) => { const f = e.target.files?.[0]; if (f) void upload(f); }} /></div>
            {busy && <Loading label="Uploading" />}
            <div><Button onClick={() => setStep(0)}>Back</Button></div>
          </div>
        )}
        {step === 2 && file && (
          <div className="stack">
            <p>Uploaded <b>{file.filename}</b> ({fmtBytes(file.size_bytes)}) · <span className="mono">{file.sha256.slice(0, 16)}…</span></p>
            {!val && <div><Button variant="primary" onClick={validate} disabled={busy}>{busy ? "Validating…" : "Validate against reference"}</Button></div>}
            {val && (<>
              <p><Badge tone={val.status === "INVALID" ? "red" : val.status === "VALID" ? "green" : "amber"}>{humanize(val.status)}</Badge> {val.n_records} records checked</p>
              {val.issues.length > 0 && <div className="table-wrap"><table className="table"><caption className="sr-only">Validation issues</caption><thead><tr><th>Severity</th><th>Code</th><th>Line</th><th>Message</th></tr></thead><tbody>{val.issues.map((i, k) => <tr key={k}><td>{i.severity}</td><td className="mono">{i.code}</td><td>{i.line ?? "—"}</td><td>{i.message}</td></tr>)}</tbody></table></div>}
              <div className="chips"><Button onClick={() => { setFile(null); setVal(null); setStep(1); }}>Upload a different file</Button><Button variant="primary" disabled={val.status === "INVALID"} onClick={() => setStep(3)}>Continue</Button></div>
            </>)}
          </div>
        )}
        {step === 3 && (
          <div className="stack">
            <div className="two-col">
              <Field label="Pipeline profile" htmlFor="w-p"><select id="w-p" value={profile} onChange={(e) => setProfile(e.target.value)}>{profiles?.items.map((p) => <option key={p.id} value={p.id}>{p.name} {p.version}</option>)}</select></Field>
              <Field label="Reference genome" htmlFor="w-r" hint="Must match the sample's declared build"><select id="w-r" value={refId} onChange={(e) => setRefId(e.target.value)}>{genomes.map((r) => <option key={r.id} value={r.id}>{r.name} ({r.assembly})</option>)}</select></Field>
            </div>
            <p className="muted small">Evidence sources, annotation, and rule-set versions are recorded with the run. Research use only.</p>
            <div className="chips"><Button onClick={() => setStep(2)}>Back</Button><Button variant="primary" onClick={run} disabled={busy}>{busy ? "Starting…" : "Run analysis"}</Button></div>
          </div>
        )}
      </Card>
    </>
  );
}
export default function NewAnalysisPage() { return <Suspense fallback={<Loading />}><Wizard /></Suspense>; }
