import test from "node:test";
import assert from "node:assert/strict";
import { applyListQuery, parseError, toQuery } from "../lib/api";

const rows = [
  { id: "a", gene: "TP", points: 8, level: "X" }, { id: "b", gene: "KR", points: 3, level: "Y" }, { id: "c", gene: "TP", points: 5, level: "Y" },
];
test("toQuery drops empty values", () => { assert.equal(toQuery({ a: 1, b: "", c: null, d: undefined, e: false }), "?a=1&e=false"); assert.equal(toQuery({}), ""); });
test("parseError understands the API envelope, FastAPI validation errors and network failure", () => {
  const e = parseError(404, { error: { code: "NOT_FOUND", message: "nope", request_id: "r1" } });
  assert.deepEqual([e.status, e.code, e.message, e.requestId], [404, "NOT_FOUND", "nope", "r1"]);
  assert.equal(parseError(422, { detail: [{ msg: "bad a" }, { msg: "bad b" }] }).message, "bad a; bad b");
  assert.match(parseError(0, null).message, /Cannot reach the API/);
});
test("applyListQuery: filter, sort desc, paginate (static demo only)", () => {
  assert.equal(applyListQuery(rows, { gene: "TP" }).total, 2);
  assert.deepEqual(applyListQuery(rows, { sort: "points", order: "desc" }).items.map((r) => r.id), ["a", "c", "b"]);
  const p = applyListQuery(rows, { page: 2, page_size: 2 });
  assert.deepEqual([p.items.length, p.total, p.page], [1, 3, 2]);
  assert.equal(applyListQuery(rows, { q: "kr" }).items[0].id, "b");
  assert.equal(applyListQuery(rows, { unknown_key: "zzz" }).total, 3);
});
