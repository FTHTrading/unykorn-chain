import { test } from "node:test";
import assert from "node:assert/strict";
import { canonical, leafOf, merkleRoot, merkleProof, verifyProof, sha256 } from "./lib.mjs";

test("canonical JSON sorts keys and drops undefined", () => {
  assert.equal(canonical({ b: 1, a: { d: 2, c: [3, { f: 1, e: 0 }] }, x: undefined }), '{"a":{"c":[3,{"e":0,"f":1}],"d":2},"b":1}');
});

test("leaf depends on type and content, not key order", () => {
  assert.equal(leafOf("message", { id: 1, text: "hi" }), leafOf("message", { text: "hi", id: 1 }));
  assert.notEqual(leafOf("message", { id: 1 }), leafOf("checkin", { id: 1 }));
});

test("merkle root of one leaf is the leaf; proofs verify for every index, odd counts too", () => {
  const leaves = [1, 2, 3, 4, 5].map((n) => sha256("leaf" + n));
  assert.equal(merkleRoot([leaves[0]]), leaves[0]);
  const root = merkleRoot(leaves);
  leaves.forEach((l, i) => assert.ok(verifyProof(l, merkleProof(leaves, i), root), "index " + i));
});

test("a tampered leaf or wrong root fails verification", () => {
  const leaves = [1, 2, 3].map((n) => sha256("x" + n));
  const root = merkleRoot(leaves);
  assert.equal(verifyProof(sha256("forged"), merkleProof(leaves, 1), root), false);
  assert.equal(verifyProof(leaves[1], merkleProof(leaves, 1), sha256("other")), false);
  assert.throws(() => merkleRoot([]));
});

import { deskSeq, onchainSeq } from "./lib.mjs";

test("registry v2: desk seq continues the old numbering; the seed (new seq 1) restates old seq N", () => {
  const base = { desk: 13, rail: 10, agents: 1 };
  assert.equal(deskSeq(base, "desk", 1), 13);
  assert.equal(deskSeq(base, "desk", 2), 14);
  assert.equal(deskSeq(base, "rail", 5), 14);
  assert.equal(deskSeq(base, "agents", 2), 2);
  assert.equal(onchainSeq(base, "desk", 14), 2);
  for (let s = 1; s < 50; s++) assert.equal(onchainSeq(base, "rail", deskSeq(base, "rail", s)), s);
});

test("registry v2: no base (old registry) means seq passes through unchanged", () => {
  assert.equal(deskSeq({}, "desk", 7), 7);
  assert.equal(deskSeq(null, "desk", 7), 7);
});

test("registry v2: a bad base is refused, never guessed", () => {
  assert.throws(() => deskSeq({ desk: 0 }, "desk", 2));
  assert.throws(() => deskSeq({ desk: 1.5 }, "desk", 2));
  assert.throws(() => deskSeq({ desk: 13 }, "desk", 0));
  assert.throws(() => onchainSeq({ desk: 13 }, "desk", 12));
});

import { brokersHeadRecord } from "./lib.mjs";
test("brokers: one record per new verified receipt-chain head, none when unchanged", () => {
  const v = { verified: true, length: 110, head: "a".repeat(64), firstAt: "2026-09-12T06:35:36.660Z", lastAt: "2026-09-30T03:55:43.574Z", brokenAt: null };
  const r = brokersHeadRecord(v, {});
  assert.equal(r.type, "receipt-head");
  assert.equal(r.id, "110@" + "a".repeat(16));
  assert.equal(r.at, v.lastAt);
  assert.deepEqual(r.row, { source: "rwa.unykorn.org/api/v1/receipts/verify", length: 110, head: v.head, first_at: v.firstAt, last_at: v.lastAt });
  assert.equal(brokersHeadRecord(v, { head: v.head }), null);
  assert.equal(brokersHeadRecord({ ...v, length: 0, head: "0".repeat(64) }, {}), null);
});
test("brokers: a broken or malformed chain throws instead of recording", () => {
  assert.throws(() => brokersHeadRecord({ verified: false, length: 5, head: null, brokenAt: { seq: 3, reason: "x" } }, {}), /does not verify.*seq 3/);
  assert.throws(() => brokersHeadRecord({ verified: true, length: 5, head: "zz" }, {}), /malformed/);
});
