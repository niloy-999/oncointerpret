"use client";
import { useState } from "react";
import { Card, DataTable, Drawer, ErrorState, LevelChip, Loading, PageHeader, Pagination, ReviewChip, Field, type Column } from "@/components/ui";
import { VariantDetailView } from "@/components/variant";
import { variantLabel } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { Page, VariantRow } from "@/lib/types";

export default function ReviewPage() {
  const [status, setStatus] = useState("PENDING_REVIEW");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<VariantRow | null>(null);
  const { data, error, loading, reload } = useApi<Page<VariantRow>>("/variants", { review_status: status, filter_status: "PASS", sort: "points", order: "desc", page, page_size: 25 });
  const cols: Column<VariantRow>[] = [
    { key: "case_code", header: "Case" }, { key: "gene_symbol", header: "Gene", render: (r) => <b>{r.gene_symbol ?? "—"}</b> }, { key: "hgvs_c", header: "Variant", render: (r) => <span className="mono">{r.hgvs_c ?? r.key}{r.hgvs_p ? ` (${r.hgvs_p})` : ""}</span> },
    { key: "candidate_level", header: "Automated level", render: (r) => <LevelChip level={r.candidate_level} /> }, { key: "tier_hint", header: "Tier hint", render: (r) => r.tier_hint ?? "—" },
    { key: "evidence_count", header: "Evidence", align: "right" }, { key: "review_status", header: "Review", render: (r) => <ReviewChip status={r.review_status} /> },
  ];
  return (
    <>
      <PageHeader title="Review" subtitle="Reviewer decisions are stored separately from automated prioritization, with a required rationale and full history." />
      <Card>
        <div className="filters"><Field label="Status" htmlFor="r-s"><select id="r-s" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}><option value="PENDING_REVIEW">Pending review</option><option value="NEEDS_MORE_EVIDENCE">Needs more evidence</option><option value="REVIEWED">Reviewed</option></select></Field></div>
        {error && <ErrorState error={error} retry={reload} />}
        {loading && !data ? <Loading /> : data && <><DataTable columns={cols} rows={data.items} caption="Review queue" onRowClick={setOpen} rowKey={(r) => r.id} /><Pagination page={data.page} pageSize={data.page_size} total={data.total} onPage={setPage} /></>}
      </Card>
      <Drawer open={!!open} onClose={() => setOpen(null)} title={open ? variantLabel(open) : "Variant"} wide>{open && <VariantDetailView id={open.id} onChanged={reload} />}</Drawer>
    </>
  );
}
