// Pure chart geometry (unit-tested): no DOM, no React.
export interface Pt { x: number; y: number }
/** Axis scale with "nice" integer-friendly ticks (1/2/5 x 10^n), at most `maxTicks` intervals, ~10% headroom. */
export function niceScale(maxValue: number, maxTicks = 4): { max: number; ticks: number[] } {
  const target = maxValue <= 0 ? maxTicks : Math.max(1, maxValue * 1.1);
  for (let pow = 1; ; pow *= 10) {
    for (const m of [1, 2, 5]) {
      const step = m * pow;
      const n = Math.ceil(target / step);
      if (n <= maxTicks) {
        const k = Math.max(n, maxValue <= 0 ? 4 : 1);
        return { max: k * step, ticks: Array.from({ length: k + 1 }, (_, t) => t * step) };
      }
    }
  }
}
export function scalePoints(values: number[], w: number, h: number, max: number, padX = 0): Pt[] {
  const n = values.length;
  return values.map((v, i) => ({ x: padX + (n === 1 ? (w - 2 * padX) / 2 : (i * (w - 2 * padX)) / (n - 1)), y: h - (Math.min(v, max) / max) * h }));
}
/** Monotone-ish smooth path (Catmull-Rom to Bezier, tension 0.5), clamped so it never overshoots the plot. */
export function smoothPath(pts: Pt[], minY = -Infinity, maxY = Infinity): string {
  if (pts.length === 0) return "";
  if (pts.length === 1) return `M${pts[0].x.toFixed(1)},${pts[0].y.toFixed(1)}`;
  const cl = (y: number) => Math.min(maxY, Math.max(minY, y));
  let d = `M${pts[0].x.toFixed(1)},${pts[0].y.toFixed(1)}`;
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[i - 1] ?? pts[i], p1 = pts[i], p2 = pts[i + 1], p3 = pts[i + 2] ?? p2;
    const c1 = { x: p1.x + (p2.x - p0.x) / 6, y: cl(p1.y + (p2.y - p0.y) / 6) };
    const c2 = { x: p2.x - (p3.x - p1.x) / 6, y: cl(p2.y - (p3.y - p1.y) / 6) };
    d += ` C${c1.x.toFixed(1)},${c1.y.toFixed(1)} ${c2.x.toFixed(1)},${c2.y.toFixed(1)} ${p2.x.toFixed(1)},${p2.y.toFixed(1)}`;
  }
  return d;
}
export function areaPath(pts: Pt[], h: number, minY = -Infinity, maxY = Infinity): string {
  if (pts.length < 2) return "";
  return `${smoothPath(pts, minY, maxY)} L${pts[pts.length - 1].x.toFixed(1)},${h} L${pts[0].x.toFixed(1)},${h} Z`;
}
/** SVG arc for a ring gauge; fraction in [0,1]. Returns "" for 0. */
export function arcPath(cx: number, cy: number, r: number, fraction: number): string {
  const f = Math.max(0, Math.min(1, fraction));
  if (f === 0) return "";
  if (f >= 0.9999) return `M${cx},${cy - r} A${r},${r} 0 1 1 ${cx - 0.01},${cy - r}`;
  const a = f * 2 * Math.PI - Math.PI / 2;
  const x = cx + r * Math.cos(a), y = cy + r * Math.sin(a);
  return `M${cx},${cy - r} A${r},${r} 0 ${f > 0.5 ? 1 : 0} 1 ${x.toFixed(2)},${y.toFixed(2)}`;
}
export function xLabelIndexes(n: number, want = 5): number[] {
  if (n <= want) return Array.from({ length: n }, (_, i) => i);
  return Array.from({ length: want }, (_, i) => Math.round((i * (n - 1)) / (want - 1)));
}
