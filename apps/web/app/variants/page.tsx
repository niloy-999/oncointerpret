"use client";
import { Suspense, useState } from "react";
import { Badge, Card, DataTable, Drawer, ErrorState, Field, LevelChip, Loading, PageHeader, Pagination, ReviewChip, type Column } from "@/components/ui";
import { VariantDetailView } from "@/components/variant";
import { fmtAf, fmtPct, variantLabel } from "@/lib/format";
import { useApi, useDebounced } from "@/lib/hooks";
import { useSearchParams } from "@/lib/nav";
import type { AnalysisRow, Page, VariantRow } from "@/lib/types";

const CONS = ["missense_variant", "stop_gained", "frameshift_variant", "inframe_deletion", "inframe_insertion", "synonymous_variant", "splice_donor_variant", "splice_region_variant", "intron_variant", "5_prime_UTR_variant", "intergenic_variant"];
const ALL_COLS = ["gene", "variant", "consequence", "vaf", "depth", "clinvar", "gnomad", "evidence", "level", "tier", "qc", "review"] as const;

function Explorer() {
  const sp = useSearchParams();
  const [q, setQ] = useState(sp.get("q") ?? "");
  const [analysis, setAnalysis] = useState(sp.get("analysis") ?? "");
  const [level, setLevel] = useState("");
  const [cons, setCons] = useState("");
  const [review, setReview] = useState("");
  const [hideFiltered, setHideFiltered] = useState(false);
  const [sort, setSort] = useState("points");
  const [order, setOrder] = useState<"asc" | "desc">("desc");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<VariantRow | null>(null);
  const [cols, setCols] = useState<Record<string, boolean>>(Object.fromEntries(ALL_COLS.map((c) => [c, true])));
  const dq = useDebounced(q);
  const { data: runs } = useApi<Page<AnalysisRow>>("/analyses", { status: "COMPLETED", page_size: 100 });
  const { data, error, loading, reload } = useApi<Page<VariantRow>>("/variants", { q: dq, analysis_id: analysis, candidate_level: level, consequence: cons, review_status: review, filter_status: hideFiltered ? "PASS" : "", sort, order, page, page_size: 25 });
  const onSort = (k: string) => { if (sort === k) setOrder(order === "asc" ? "desc" : "asc"); else { setSort(k); setOrder("desc"); } setPage(1); };
  const all: Column<VariantRow>[] = [
    { key: "gene_symbol", header: "Gene", sortable: true, render: (r) => <b>{r.gene_symbol ?? "—"}</b> },
    { key: "hgvs_c", header: "Variant", render: (r) => <span className="mono">{r.hgvs_c ?? r.key}{r.hgvs_p ? ` (${r.hgvs_p})` : ""}</span> },
    { key: "consequence", header: "Consequence", sortable: true, render: (r) => r.consequence ?? "—" },
    { key: "vaf", header: "VAF", sortable: true, align: "right", render: (r) => (r.vaf === null ? "—" : fmtPct(r.vaf * 100, 1)) },
    { key: "depth", header: "Depth", sortable: true, align: "right", render: (r) => r.depth ?? "—" },
    { key: "clinvar", header: "ClinVar", render: (r) => r.clinvar ?? "—" },
    { key: "gnomad_af", header: "gnomAD AF", sortable: true, align: "right", render: (r) => fmtAf(r.gnomad_af) },
    { key: "evidence_count", header: "Evidence", sortable: true, align: "right" },
    { key: "points", header: "Candidate level", sortable: true, render: (r) => <LevelChip level={r.candidate_level} /> },
    { key: "tier_hint", header: "Tier hint", render: (r) => r.tier_hint ?? "—" },
    { key: "filter_status", header: "QC", render: (r) => (r.filter_status === "PASS" ? <Badge tone="green">PASS</Badge> : <Badge tone="red" title={r.filter_reasons.join(", ")}>Filtered</Badge>) },
    { key: "review_status", header: "Review", render: (r) => <ReviewChip status={r.review_status} /> },
  ];
  const keys = ["gene", "variant", "consequence", "vaf", "depth", "clinvar", "gnomad", "evidence", "level", "tier", "qc", "review"];
  const columns = all.filter((_, i) => cols[keys[i]]);
  return (
    <>
      <PageHeader title="Variants" subtitle="Every variant is listed, including technically filtered ones. Levels are automated prioritization, not clinical classification." />
      <Card>
        <div className="filters" role="search" aria-label="Variant filters">
          <Field label="Search" htmlFor="f-q"><input id="f-q" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} placeholder="Gene, HGVS, case…" /></Field>
          <Field label="Analysis" htmlFor="f-an"><select id="f-an" value={analysis} onChange={(e) => { setAnalysis(e.target.value); setPage(1); }}><option value="">All completed analyses</option>{runs?.items.map((r) => <option key={r.id} value={r.id}>{r.case_code} · {r.sample_code}</option>)}</select></Field>
          <Field label="Candidate level" htmlFor="f-lv"><select id="f-lv" value={level} onChange={(e) => { setLevel(e.target.value); setPage(1); }}><option value="">Any</option>{["CANDIDATE_HIGH", "CANDIDATE", "INSUFFICIENT_EVIDENCE", "LOW_PRIORITY", "NOT_ASSESSED", "FILTERED_TECHNICAL"].map((l) => <option key={l} value={l}>{l.replace(/_/g, " ").toLowerCase()}</option>)}</select></Field>
          <Field label="Consequence" htmlFor="f-cs"><select id="f-cs" value={cons} onChange={(e) => { setCons(e.target.value); setPage(1); }}><option value="">Any</option>{CONS.map((c) => <option key={c} value={c}>{c}</option>)}</select></Field>
          <Field label="Review" htmlFor="f-rv"><select id="f-rv" value={review} onChange={(e) => { setReview(e.target.value); setPage(1); }}><option value="">Any</option><option value="PENDING_REVIEW">Pending review</option><option value="REVIEWED">Reviewed</option><option value="NEEDS_MORE_EVIDENCE">Needs more evidence</option></select></Field>
          <label className="check"><input type="checkbox" checked={hideFiltered} onChange={(e) => { setHideFiltered(e.target.checked); setPage(1); }} /> Hide technically filtered</label>
          <details className="colmenu"><summary className="btn">Columns</summary><div className="pop-inline">{ALL_COLS.map((c) => <label key={c} className="check"><input type="checkbox" checked={cols[c]} onChange={(e) => setCols({ ...cols, [c]: e.target.checked })} /> {c}</label>)}</div></details>
        </div>
        {error && <ErrorState error={error} retry={reload} />}
        {loading && !data ? <Loading /> : data && (
          <>
            <DataTable<VariantRow> columns={columns} rows={data.items} caption="Variants" sort={sort} order={order} onSort={onSort} onRowClick={setOpen} rowKey={(r) => r.id} />
            <Pagination page={data.page} pageSize={data.page_size} total={data.total} onPage={setPage} />
          </>
        )}
      </Card>
      <Drawer open={!!open} onClose={() => setOpen(null)} title={open ? variantLabel(open) : "Variant"} wide>{open && <VariantDetailView id={open.id} onChanged={reload} />}</Drawer>
    </>
  );
}
export default function VariantsPage() { return <Suspense fallback={<Loading />}><Explorer /></Suspense>; }
