"use client";
import { useState, type FormEvent } from "react";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtAf, fmtPct, humanize, variantLabel } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { VariantDetail } from "@/lib/types";
import { Badge, Button, Card, EmptyState, ErrorState, LevelChip, Loading, ReviewChip, SyntheticTag } from "./ui";

const CLASSES = ["", "Oncogenic", "Likely oncogenic", "Variant of uncertain significance", "Likely benign", "Benign"];
const TIERS = ["", "Tier I", "Tier II", "Tier III", "Tier IV"];

function NoteForm({ id, onDone }: { id: string; onDone: () => void }) {
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null);
  async function submit(e: FormEvent) {
    e.preventDefault(); setErr(null);
    try { await api.post(`/variants/${id}/notes`, { note: note.trim() }); setNote(""); onDone(); } catch (x) { setErr(x instanceof ApiError ? x.message : "Could not save the note"); }
  }
  return (
    <form onSubmit={submit} className="stack" aria-label="Add reviewer note">
      <div className="field"><label htmlFor="nt-text">Add a note</label><textarea id="nt-text" required minLength={3} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Observations, follow-ups, caveats. Never enter direct patient identifiers." /></div>
      {err && <p className="form-error" role="alert">{err}</p>}
      <div><Button type="submit" disabled={note.trim().length < 3}>Add note</Button></div>
    </form>
  );
}

function ReviewForm({ id, onDone }: { id: string; onDone: () => void }) {
  const [status, setStatus] = useState("REVIEWED");
  const [tier, setTier] = useState("");
  const [cls, setCls] = useState("");
  const [why, setWhy] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (why.trim().length < 10) { setErr("Enter a rationale of at least 10 characters. Reviewer decisions are recorded with their reasoning."); return; }
    setBusy(true); setErr(null);
    try { await api.post(`/variants/${id}/reviews`, { review_status: status, tier: tier || null, classification: cls || null, rationale: why.trim() }); setWhy(""); onDone(); }
    catch (x) { setErr(x instanceof ApiError ? x.message : "Could not save the review"); }
    finally { setBusy(false); }
  }
  return (
    <form onSubmit={submit} className="stack" aria-label="Record review decision">
      <div className="two-col">
        <div className="field"><label htmlFor="rv-status">Review status</label><select id="rv-status" value={status} onChange={(e) => setStatus(e.target.value)}><option value="REVIEWED">Reviewed</option><option value="NEEDS_MORE_EVIDENCE">Needs more evidence</option><option value="PENDING_REVIEW">Pending review</option></select></div>
        <div className="field"><label htmlFor="rv-tier">Reviewer-assigned tier</label><select id="rv-tier" value={tier} onChange={(e) => setTier(e.target.value)}>{TIERS.map((t) => <option key={t} value={t}>{t || "Not assigned"}</option>)}</select></div>
        <div className="field"><label htmlFor="rv-class">Reviewer classification</label><select id="rv-class" value={cls} onChange={(e) => setCls(e.target.value)}>{CLASSES.map((t) => <option key={t} value={t}>{t || "Not classified"}</option>)}</select></div>
      </div>
      <div className="field"><label htmlFor="rv-why">Rationale (required)</label><textarea id="rv-why" value={why} onChange={(e) => setWhy(e.target.value)} placeholder="Cite the evidence you relied on and any caveats." /></div>
      {err && <p className="form-error" role="alert">{err}</p>}
      <div><Button type="submit" variant="primary" disabled={busy}>{busy ? "Saving…" : "Save decision"}</Button></div>
    </form>
  );
}

export function VariantDetailView({ id, onChanged }: { id: string; onChanged?: () => void }) {
  const { data: v, error, loading, reload } = useApi<VariantDetail>(`/variants/${id}`);
  const { can } = useAuth();
  if (loading && !v) return <Loading label="Loading variant" />;
  if (error) return <ErrorState error={error} retry={reload} />;
  if (!v) return null;
  const a = v.annotations[0];
  const popRec = v.evidence.find((e) => e.source === "gnomAD");
  return (
    <div className="stack">
      <div>
        <div className="chips" style={{ marginBottom: 8 }}><LevelChip level={v.candidate_level} /><ReviewChip status={v.review_status} />{v.tier_hint && <Badge tone="blue" title={v.assessment.tier_hint_basis ?? undefined}>Tier hint {v.tier_hint}</Badge>}{v.synthetic && <SyntheticTag />}</div>
        <h3 style={{ fontSize: 22 }}>{variantLabel(v)}</h3>
        <p className="muted mono" style={{ margin: "6px 0 0" }}>{v.key}</p>
        <p className="muted small">{v.assessment.notice}</p>
      </div>

      <Card title="Technical QC" id="qc">
        <dl className="kv">
          <dt>Filter</dt><dd>{v.filter_status === "PASS" ? <Badge tone="green">PASS</Badge> : <><Badge tone="red">FILTERED</Badge> {v.filter_reasons.join(", ")}</>}</dd>
          <dt>VAF / depth</dt><dd>{v.vaf === null ? "not reported" : fmtPct(v.vaf * 100, 1)} · depth {v.depth ?? "not reported"} · alt reads {v.alt_depth ?? "—"} · genotype {v.genotype ?? "—"}</dd>
          <dt>Normalization</dt><dd>{v.normalization_changed ? `Changed: input ${v.original.chrom}:${v.original.pos} ${v.original.ref}>${v.original.alt} → left-aligned/trimmed` : "Input already normalized"}{v.original.n_alts > 1 ? " · multiallelic site split" : ""}</dd>
          {v.normal && (<><dt>Matched normal</dt><dd>{v.normal.evaluable ? `VAF ${v.normal.vaf === null ? "—" : fmtPct(v.normal.vaf * 100, 1)} at depth ${v.normal.depth}` : "not evaluable (low/no coverage)"}{v.normal.alt_detected ? " · alt allele detected (probable germline)" : ""}</dd></>)}
          {v.qc_notes.length > 0 && (<><dt>Notes</dt><dd>{v.qc_notes.map(humanize).join(" · ")}</dd></>)}
        </dl>
      </Card>

      <Card title="Prioritization rationale" id="why">
        <ul className="reasons">{v.assessment.reasons.map((r, i) => <li key={i}><span className="mono">{r.rule_id}</span> {r.text}{r.points ? ` (+${r.points})` : ""}</li>)}</ul>
        <p className="muted small">Ordering aid only: {v.points} point(s) under {v.assessment.rule_set_version}; points are not a probability. {v.assessment.tier_hint_basis}</p>
      </Card>

      <Card title="Annotation" id="ann">
        {v.annotations.length === 0 ? <EmptyState title="No annotation available" hint="Consequence annotation was not produced for this variant." /> : (
          <div className="table-wrap"><table className="table"><caption className="sr-only">Transcript annotations</caption>
            <thead><tr><th>Transcript</th><th>Consequence</th><th>HGVS c.</th><th>HGVS p.</th><th>Exon</th></tr></thead>
            <tbody>{v.annotations.map((x, i) => <tr key={i}><td className="mono">{x.transcript_id ?? "—"}{x.canonical ? " ★" : ""}</td><td>{x.consequence}</td><td className="mono">{x.hgvs_c ?? "—"}</td><td className="mono">{x.hgvs_p ?? "—"}</td><td>{x.exon ?? x.intron ?? "—"}</td></tr>)}</tbody></table></div>
        )}
        {a && <p className="muted small">Source: {a.annotation_source} {a.annotation_version}. Canonical transcript marked ★. Impact {a.impact}.</p>}
      </Card>

      <Card title={`Evidence (${v.evidence.length})`} id="ev">
        {v.evidence.length === 0 ? <EmptyState title="No evidence records" hint="No configured source returned a record for this exact variant. Absence of evidence is not evidence of absence." /> : (
          <div className="stack">{v.evidence.map((e, i) => (
            <div key={i} className="evidence-item">
              <div className="chips"><Badge tone="blue">{e.source}</Badge><Badge>{humanize(e.evidence_category)}</Badge>{e.evidence_level && <Badge tone="purple">Level {e.evidence_level}</Badge>}{e.direction && <Badge>{humanize(e.direction)}</Badge>}</div>
              <p style={{ margin: "6px 0 2px" }}>{e.assertion ?? e.statement}{e.therapy ? ` · therapy: ${e.therapy}` : ""}{e.disease_context ? ` · ${e.disease_context}` : ""}</p>
              <p className="muted small">Record {e.source_record_id ?? "—"} · release {e.source_release ?? "unknown"} · retrieved {e.retrieved_at?.slice(0, 10) ?? "unknown"} · parser {e.parser_version}{e.source_url && !e.source_url.startsWith("synthetic:") ? <> · <a href={e.source_url} target="_blank" rel="noopener noreferrer">source</a></> : null}</p>
              {e.statement && e.statement !== e.assertion && <p className="muted small">{e.statement}</p>}
            </div>))}</div>
        )}
        <p className="muted small">Population frequency: {popRec ? `gnomAD-format snapshot AF ${fmtAf(popRec.payload.af)}` : "not found in the configured snapshot (a subset snapshot cannot show absence)"}.</p>
      </Card>

      {v.cohort && (
        <Card title="Cohort context" id="co">
          <p style={{ margin: 0 }}><b>{v.cohort.gene}</b> is mutated in <b>{v.cohort.n_gene_mutated}</b> of <b>{v.cohort.n_profiled}</b> profiled samples ({fmtPct(v.cohort.gene_frequency * 100, 1)}) in <i>{v.cohort.study_name ?? v.cohort.study_id}</i>.
            {v.cohort.protein_change && v.cohort.n_protein_change !== null ? <> The exact change {v.cohort.protein_change} appears in {v.cohort.n_protein_change} ({fmtPct(v.cohort.protein_change_frequency * 100, 1)}).</> : null}</p>
          <p className="muted small">{v.cohort.scope}</p>
        </Card>
      )}

      <Card title={`Notes (${v.notes.length})`} id="notes">
        {v.notes.length === 0 ? <p className="muted">No notes yet.</p> : <ul className="reasons">{v.notes.map((n) => <li key={n.id}>{n.note} <span className="muted small">({n.created_by}, {n.created_at.slice(0, 16).replace("T", " ")} UTC)</span></li>)}</ul>}
        {can("note:write") ? <NoteForm id={id} onDone={() => { reload(); onChanged?.(); }} /> : <p className="muted small">Your role cannot add notes.</p>}
      </Card>

      <Card title="Review" id="rev">
        {v.reviews.length === 0 ? <p className="muted">No reviewer decision yet. Everything above is automated.</p> : (
          <ul className="reasons">{v.reviews.map((r) => <li key={r.id}><b>{humanize(r.review_status)}</b> {r.tier ?? ""} {r.classification ?? ""} — {r.rationale} <span className="muted small">({r.reviewed_by}, {r.reviewed_at.slice(0, 16).replace("T", " ")} UTC)</span></li>)}</ul>
        )}
        {can("review:write") ? <ReviewForm id={id} onDone={() => { reload(); onChanged?.(); }} /> : <p className="muted small">Your role cannot record review decisions.</p>}
      </Card>
    </div>
  );
}
