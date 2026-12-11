import test from "node:test";
import assert from "node:assert/strict";
import { arcPath, niceScale, scalePoints, smoothPath, xLabelIndexes } from "../lib/charts";

test("niceScale gives integer ticks with headroom", () => {
  assert.deepEqual(niceScale(3), { max: 4, ticks: [0, 1, 2, 3, 4] });
  assert.deepEqual(niceScale(0).ticks, [0, 1, 2, 3, 4]);
  const s = niceScale(12);
  assert.ok(s.max >= 12 && s.ticks.every(Number.isInteger) && s.ticks.length <= 5);
  assert.ok(niceScale(1234).max >= 1234);
});
test("scalePoints maps value range onto height (SVG y grows downward)", () => {
  const p = scalePoints([0, 5, 10], 100, 50, 10);
  assert.deepEqual(p.map((q) => q.x), [0, 50, 100]);
  assert.deepEqual(p.map((q) => q.y), [50, 25, 0]);
  assert.equal(scalePoints([3], 100, 50, 10)[0].x, 50);
});
test("smoothPath is clamped inside the plot", () => {
  const d = smoothPath([{ x: 0, y: 50 }, { x: 10, y: 0 }, { x: 20, y: 50 }, { x: 30, y: 0 }], 0, 50);
  const ys = [...d.matchAll(/[, ](-?\d+\.?\d*)(?= |$)/g)].map((m) => Number(m[1]));
  assert.ok(ys.every((y) => y >= -0.01 && y <= 50.01), d);
  assert.equal(smoothPath([]), "");
});
test("arcPath: empty at 0, full ring near 1, large-arc flag flips at 0.5", () => {
  assert.equal(arcPath(50, 50, 38, 0), "");
  assert.match(arcPath(50, 50, 38, 0.25), / 0 0 1 /);
  assert.match(arcPath(50, 50, 38, 0.75), / 0 1 1 /);
  assert.match(arcPath(50, 50, 38, 1), /A38,38 0 1 1/);
  assert.equal(arcPath(50, 50, 38, 5), arcPath(50, 50, 38, 1));
});
test("xLabelIndexes spans first..last", () => {
  assert.deepEqual(xLabelIndexes(3), [0, 1, 2]);
  const x = xLabelIndexes(30, 5);
  assert.equal(x[0], 0); assert.equal(x[x.length - 1], 29); assert.equal(x.length, 5);
});
