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
