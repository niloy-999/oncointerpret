import test from "node:test";
import assert from "node:assert/strict";
import { deltaLabel, fmtAf, fmtBytes, fmtDuration, fmtNumber, fmtPct, greetingName, humanize, variantLabel } from "../lib/format";

test("fmtNumber/fmtPct handle null and rounding", () => {
  assert.equal(fmtNumber(null), "—");
  assert.equal(fmtNumber(1234.5678, 1), "1,234.6");
  assert.equal(fmtPct(66.666, 0), "67%");
  assert.equal(fmtPct(undefined), "—");
});
test("fmtAf uses exponent below 0.001 and never invents values", () => {
  assert.equal(fmtAf(null), "—");
  assert.equal(fmtAf(0), "0");
  assert.equal(fmtAf(0.00002), "2.0e-5");
  assert.equal(fmtAf(0.21), "0.21");
});
test("fmtDuration picks a sensible unit", () => {
  assert.equal(fmtDuration(0.11), "110 ms");
  assert.equal(fmtDuration(2.84), "2.8 s");
  assert.equal(fmtDuration(168), "2.8 min");
  assert.equal(fmtDuration(null), "—");
});
test("fmtBytes", () => { assert.equal(fmtBytes(0), "0 B"); assert.equal(fmtBytes(1536), "1.5 KB"); });
test("deltaLabel: null means no prior period, never infinity", () => {
  assert.deepEqual(deltaLabel(null), { text: "no prior period", dir: "none" });
  assert.deepEqual(deltaLabel(12.34), { text: "+12.3%", dir: "up" });
  assert.deepEqual(deltaLabel(-18), { text: "-18%", dir: "down" });
  assert.equal(deltaLabel(0).dir, "flat");
});
test("greetingName / humanize / variantLabel", () => {
  assert.equal(greetingName("Tasnim Ul Islam Niloy"), "Niloy");
  assert.equal(greetingName(undefined), "there");
  assert.equal(humanize("NOT_COMPUTABLE"), "Not computable");
  assert.equal(variantLabel({ gene_symbol: "G", hgvs_c: "c.1A>G", hgvs_p: "p.Met1?", key: "k" }), "G c.1A>G (p.Met1?)");
  assert.equal(variantLabel({ gene_symbol: null, hgvs_c: null, hgvs_p: null, key: "k" }), "— k");
});
