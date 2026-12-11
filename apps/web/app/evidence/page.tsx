"use client";
import { useState } from "react";
import { Badge, Card, DataTable, ErrorState, Field, Loading, PageHeader, Pagination, SourceChip, SyntheticTag, type Column } from "@/components/ui";
import { fmtNumber, humanize } from "@/lib/format";
import { useApi, useDebounced } from "@/lib/hooks";
import type { Page, SourceInfo } from "@/lib/types";

interface Row { id: string; source: string; source_record_id: string | null; source_url: string | null; gene_symbol: string | null; variant: string; hgvs_p: string | null; evidence_category: string; evidence_level: string | null; disease_context: string | null; therapy: string | null; assertion: string | null; direction: string | null; source_release: string | null; retrieved_at: string | null; case_code: string; synthetic: boolean }

export default function EvidencePage() {
  const [tab, setTab] = useState<"sources" | "records">("sources");
  const [q, setQ] = useState("");
  const [source, setSource] = useState("");
  const [cat, setCat] = useState("");
  const [page, setPage] = useState(1);
  const dq = useDebounced(q);
  const src = useApi<Page<SourceInfo>>("/evidence/sources");
  const rec = useApi<Page<Row>>(tab === "records" ? "/evidence" : null, { q: dq, source, evidence_category: cat, page, page_size: 25 });
  const sc: Column<SourceInfo>[] = [
    { key: "name", header: "Source", render: (r) => <b>{r.name}{r.synthetic && <> <SyntheticTag /></>}</b> }, { key: "status", header: "Status", render: (r) => <SourceChip status={r.status} /> },
    { key: "release_version", header: "Release", render: (r) => r.release_version ?? "—" }, { key: "retrieved_at", header: "Retrieved", render: (r) => r.retrieved_at?.slice(0, 10) ?? "—" },
    { key: "assembly", header: "Assembly", render: (r) => r.assembly ?? "—" }, { key: "coverage", header: "Coverage", render: (r) => r.coverage ?? "—" }, { key: "n_records", header: "Records", align: "right", render: (r) => fmtNumber(r.n_records) },
    { key: "reason", header: "Note", render: (r) => <span className="muted small">{r.reason ?? ""}{r.terms_url ? <> <a href={r.terms_url} target="_blank" rel="noopener noreferrer">terms</a></> : null}</span> },
  ];
  const rc: Column<Row>[] = [
    { key: "source", header: "Source", render: (r) => <Badge tone="blue">{r.source}</Badge> }, { key: "gene_symbol", header: "Gene", render: (r) => <b>{r.gene_symbol ?? "—"}</b> },
    { key: "variant", header: "Variant", render: (r) => <span className="mono">{r.variant}{r.hgvs_p ? ` (${r.hgvs_p})` : ""}</span> }, { key: "evidence_category", header: "Category", render: (r) => humanize(r.evidence_category) },
    { key: "evidence_level", header: "Level", render: (r) => r.evidence_level ?? "—" }, { key: "disease_context", header: "Disease", render: (r) => r.disease_context ?? "—" },
    { key: "assertion", header: "Assertion", render: (r) => `${r.assertion ?? "—"}${r.therapy ? ` · ${r.therapy}` : ""}` }, { key: "source_record_id", header: "Record", render: (r) => <span className="mono">{r.source_record_id ?? "—"}</span> },
    { key: "source_release", header: "Release", render: (r) => r.source_release ?? "—" },
  ];
  return (
    <>
      <PageHeader title="Knowledge Base" subtitle="Evidence sources and the individual source records behind each variant, with release and retrieval provenance." />
      <div className="tabs" role="tablist"><button role="tab" aria-selected={tab === "sources"} onClick={() => setTab("sources")}>Sources</button><button role="tab" aria-selected={tab === "records"} onClick={() => setTab("records")}>Records</button></div>
      {tab === "sources" && <Card>{src.error && <ErrorState error={src.error} retry={src.reload} />}{src.loading && !src.data ? <Loading /> : src.data && <DataTable columns={sc} rows={src.data.items} caption="Evidence sources" rowKey={(r) => r.name} />}
        <p className="muted small" style={{ marginTop: 10 }}>COSMIC and OncoKB require a licence; they are shown as unavailable and are never queried or imitated. A subset snapshot cannot show that a variant is absent from a database.</p></Card>}
      {tab === "records" && (
        <Card>
          <div className="filters">
            <Field label="Search" htmlFor="e-q"><input id="e-q" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} placeholder="Gene, therapy, disease…" /></Field>
            <Field label="Source" htmlFor="e-s"><select id="e-s" value={source} onChange={(e) => { setSource(e.target.value); setPage(1); }}><option value="">Any</option>{["ClinVar", "gnomAD", "CIViC"].map((s) => <option key={s}>{s}</option>)}</select></Field>
            <Field label="Category" htmlFor="e-c"><select id="e-c" value={cat} onChange={(e) => { setCat(e.target.value); setPage(1); }}><option value="">Any</option>{["CLINICAL_SIGNIFICANCE", "POPULATION_FREQUENCY", "THERAPEUTIC_ASSOCIATION", "PROGNOSTIC", "DIAGNOSTIC"].map((s) => <option key={s} value={s}>{humanize(s)}</option>)}</select></Field>
          </div>
          {rec.error && <ErrorState error={rec.error} retry={rec.reload} />}
          {rec.loading && !rec.data ? <Loading /> : rec.data && <><DataTable columns={rc} rows={rec.data.items} caption="Evidence records" /><Pagination page={rec.data.page} pageSize={rec.data.page_size} total={rec.data.total} onPage={setPage} /></>}
        </Card>
      )}
    </>
  );
}
