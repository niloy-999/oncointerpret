"use client";
import { useId, useState, type PointerEvent } from "react";
import { areaPath, arcPath, niceScale, scalePoints, smoothPath, xLabelIndexes } from "@/lib/charts";
import { fmtShortDate } from "@/lib/format";

export interface Series { name: string; color: string; values: number[] }

export function AreaChart({ labels, series, height = 300, title }: { labels: string[]; series: Series[]; height?: number; title: string }) {
  const uid = useId().replace(/:/g, "");
  const [hover, setHover] = useState<number | null>(null);
  const W = 700, H = height, L = 44, R = 18, T = 14, B = 30;
  const pw = W - L - R, ph = H - T - B;
  const { max, ticks } = niceScale(Math.max(0, ...series.flatMap((s) => s.values)));
  const xs = xLabelIndexes(labels.length, 5);
  const geo = series.map((s) => scalePoints(s.values, pw, ph, max));
  const n = labels.length;
  const onMove = (e: PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const x = ((e.clientX - r.left) / r.width) * W - L;
    setHover(Math.max(0, Math.min(n - 1, Math.round((x / pw) * (n - 1)))));
  };
  const hx = hover === null || n < 2 ? null : L + (hover * pw) / (n - 1);
  return (
    <div className="chart-wrap">
      <svg viewBox={`0 0 ${W} ${H}`} className="chart" role="img" aria-label={title} onPointerMove={onMove} onPointerLeave={() => setHover(null)}>
        <defs>
          {series.map((s, i) => (
            <linearGradient key={i} id={`${uid}g${i}`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={s.color} stopOpacity="0.32" />
              <stop offset="100%" stopColor={s.color} stopOpacity="0.02" />
            </linearGradient>
          ))}
        </defs>
        <g transform={`translate(${L},${T})`}>
          {ticks.map((t) => {
            const y = ph - (t / max) * ph;
            return (
              <g key={t}>
                <line x1={0} x2={pw} y1={y} y2={y} className="grid-line" />
                <text x={-12} y={y + 4} textAnchor="end" className="axis-text">{t}</text>
              </g>
            );
          })}
          {xs.map((i) => (
            <g key={i}>
              <line x1={n === 1 ? pw / 2 : (i * pw) / (n - 1)} x2={n === 1 ? pw / 2 : (i * pw) / (n - 1)} y1={0} y2={ph} className="grid-line v" />
              <text x={n === 1 ? pw / 2 : (i * pw) / (n - 1)} y={ph + 20} textAnchor={i === 0 ? "start" : i === n - 1 ? "end" : "middle"} className="axis-text">{labels[i] ? fmtShortDate(labels[i]) : ""}</text>
            </g>
          ))}
          {geo.map((pts, i) => (
            <g key={i}>
              <path d={areaPath(pts, ph, 0, ph)} fill={`url(#${uid}g${i})`} />
              <path d={smoothPath(pts, 0, ph)} fill="none" stroke={series[i].color} strokeWidth={2.4} strokeLinecap="round" />
              {pts.length > 0 && <circle cx={pts[pts.length - 1].x} cy={pts[pts.length - 1].y} r={5} fill={series[i].color} stroke="var(--panel)" strokeWidth={2} />}
            </g>
          ))}
          {hx !== null && hover !== null && (
            <g>
              <line x1={hx - L} x2={hx - L} y1={0} y2={ph} className="hover-line" />
              {geo.map((pts, i) => <circle key={i} cx={pts[hover].x} cy={pts[hover].y} r={4} fill={series[i].color} />)}
            </g>
          )}
        </g>
      </svg>
      {hover !== null && hx !== null && (
        <div className="chart-tip" style={{ left: `${(hx / W) * 100}%` }} role="status">
          <strong>{labels[hover] ? fmtShortDate(labels[hover]) : ""}</strong>
          {series.map((s) => <span key={s.name}><i style={{ background: s.color }} />{s.name}: {s.values[hover]}</span>)}
        </div>
      )}
      <table className="sr-only">
        <caption>{title}</caption>
        <thead><tr><th>Date</th>{series.map((s) => <th key={s.name}>{s.name}</th>)}</tr></thead>
        <tbody>{labels.map((l, i) => <tr key={l}><td>{l}</td>{series.map((s) => <td key={s.name}>{s.values[i]}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

export function Sparkline({ values, color, width = 84, height = 34 }: { values: number[]; color: string; width?: number; height?: number }) {
  const max = Math.max(1, ...values);
  const pts = scalePoints(values.length ? values : [0, 0], width, height - 6, max).map((p) => ({ x: p.x, y: p.y + 3 }));
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} className="spark" aria-hidden="true">
      <path d={smoothPath(pts, 0, height)} fill="none" stroke={color} strokeWidth={2} strokeLinecap="round" />
    </svg>
  );
}

export type GaugeTone = "green" | "red" | "amber" | "blue" | "purple";
const TONE: Record<GaugeTone, string> = { green: "var(--green)", red: "var(--red)", amber: "var(--amber)", blue: "var(--blue)", purple: "var(--purple)" };

/** Ring gauge. `fraction === null` renders an explicit "not available" dashed ring (never an invented value). */
export function RingGauge({ display, fraction, tone, label, sub, ariaLabel }: { display: string; fraction: number | null; tone: GaugeTone; label: string; sub: string; ariaLabel: string }) {
  const r = 38, c = 50;
  return (
    <div className="gauge" role="group" aria-label={ariaLabel}>
      <svg viewBox="0 0 100 100" className="gauge-svg" aria-hidden="true">
        <circle cx={c} cy={c} r={r} className={fraction === null ? "gauge-track na" : "gauge-track"} />
        {fraction !== null && <path d={arcPath(c, c, r, fraction)} fill="none" stroke={TONE[tone]} strokeWidth={8} strokeLinecap="round" />}
        <text x={c} y={c + 5} textAnchor="middle" className={fraction === null ? "gauge-num na" : "gauge-num"}>{display}</text>
      </svg>
      <div className="gauge-label">{label}</div>
      <div className="gauge-sub">{sub}</div>
    </div>
  );
}
