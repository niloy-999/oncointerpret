"use client";
import { useState } from "react";
import { AnalysisOverview, KeyBiomarkers, SampleReport, StatsRow, VariantSummary } from "@/components/dashboard";
import { Sparkline } from "@/components/charts";
import { ErrorState, Skeleton } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { fmtDateTime, greetingName } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import type { DashboardSummary } from "@/lib/types";

export default function DashboardPage() {
  const { user, info } = useAuth();
  const [days, setDays] = useState(30);
  const { data, error, reload } = useApi<DashboardSummary>("/dashboard/summary", { days });
  const online = info?.db === "ok";
  return (
    <div className="dash">
      <div className="dash-head">
        <div>
          <h1>Welcome back, {greetingName(user?.full_name)} <span aria-hidden="true">👋</span></h1>
          <p className="lead">Explore, interpret, and understand cancer genomics with confidence.</p>
        </div>
        <div className="dash-status">
          <div className="status-line"><span className={`dot ${online ? "ok" : "bad"}`} aria-hidden="true" />{online ? "System Online" : "System Degraded"}<span className="sep" aria-hidden="true" />Last Updated: {fmtDateTime(data?.generated_at)}</div>
          {data && data.series.analyses.filter((x) => x > 0).length >= 3 && <div className="wave" aria-hidden="true"><Sparkline values={data.series.analyses} color="var(--blue)" width={220} height={46} /></div>}
        </div>
      </div>
      {error && <ErrorState error={error} retry={reload} />}
      {!data && !error && <div className="stats-grid">{[0, 1, 2, 3].map((i) => <div key={i} className="stat"><Skeleton h={56} /></div>)}</div>}
      {data && (
        <>
          <StatsRow s={data} />
          <div className="grid-main"><AnalysisOverview s={data} days={days} onDays={setDays} /><KeyBiomarkers s={data} /></div>
          <div className="grid-main lower"><VariantSummary s={data} /><SampleReport s={data} /></div>
        </>
      )}
    </div>
  );
}
