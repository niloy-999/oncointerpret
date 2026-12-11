export function fmtNumber(n: number | null | undefined, digits = 0): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return n.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}
export function fmtPct(n: number | null | undefined, digits = 0): string {
  return n === null || n === undefined ? "—" : `${fmtNumber(n, digits)}%`;
}
export function fmtAf(af: number | null | undefined): string {
  if (af === null || af === undefined) return "—";
  if (af === 0) return "0";
  return af < 0.001 ? af.toExponential(1) : af.toPrecision(2);
}
export function fmtDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "—";
  if (seconds < 1) return `${Math.round(seconds * 1000)} ms`;
  if (seconds < 60) return `${seconds.toFixed(seconds < 10 ? 1 : 0)} s`;
  const m = seconds / 60;
  return m < 60 ? `${m.toFixed(1)} min` : `${(m / 60).toFixed(1)} h`;
}
export function fmtBytes(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  const u = ["B", "KB", "MB", "GB"];
  let i = 0, v = n;
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
  return `${v.toFixed(i ? 1 : 0)} ${u[i]}`;
}
export function fmtDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString("en-US", { month: "short", day: "numeric", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "UTC" }) + " UTC";
}
export function fmtShortDate(iso: string): string {
  const d = new Date(iso + (iso.length === 10 ? "T00:00:00Z" : ""));
  return d.toLocaleString("en-US", { month: "short", day: "numeric", timeZone: "UTC" });
}
export function humanize(code: string | null | undefined): string {
  if (!code) return "—";
  const s = code.replace(/_/g, " ").toLowerCase();
  return s.charAt(0).toUpperCase() + s.slice(1);
}
export function variantLabel(v: { gene_symbol: string | null; hgvs_c: string | null; hgvs_p: string | null; key: string }): string {
  const base = v.hgvs_c ?? v.key;
  return `${v.gene_symbol ?? "—"} ${base}${v.hgvs_p ? ` (${v.hgvs_p})` : ""}`;
}
export function deltaLabel(d: number | null | undefined, unit = "%"): { text: string; dir: "up" | "down" | "flat" | "none" } {
  if (d === null || d === undefined) return { text: "no prior period", dir: "none" };
  const r = Math.round(d * 10) / 10;
  if (r === 0) return { text: `0${unit}`, dir: "flat" };
  return { text: `${r > 0 ? "+" : ""}${r}${unit}`, dir: r > 0 ? "up" : "down" };
}
export function greetingName(fullName: string | undefined): string {
  return (fullName ?? "").trim().split(/\s+/).slice(-1)[0] || "there";
}
