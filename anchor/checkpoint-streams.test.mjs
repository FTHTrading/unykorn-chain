import { test } from "node:test";
import assert from "node:assert/strict";
import { keccak256, toUtf8Bytes } from "ethers";
import { streamList, streamEntry, buildSummary, ZERO_ROOT, DEFAULT_STREAMS } from "./checkpoint-summary.mjs";

const SIX = ["desk", "rail", "agents", "brokers", "keys", "bundles"];

test("the default stream list is the six names, in order", () => {
  assert.deepEqual(streamList({}), SIX);
  assert.deepEqual(DEFAULT_STREAMS, SIX);
  assert.deepEqual(streamList({ CHECKPOINT_STREAMS: "" }), SIX);
  assert.deepEqual(streamList({ CHECKPOINT_STREAMS: "   " }), SIX);
});

test("CHECKPOINT_STREAMS is a trimmed comma list that keeps its order", () => {
  assert.deepEqual(streamList({ CHECKPOINT_STREAMS: "desk,rail,agents" }), ["desk", "rail", "agents"]);
  assert.deepEqual(streamList({ CHECKPOINT_STREAMS: " keys , desk ,rail" }), ["keys", "desk", "rail"]);
});

test("a bad or repeated stream name is refused", () => {
  assert.throws(() => streamList({ CHECKPOINT_STREAMS: "desk,,rail" }), /bad stream name/);
  assert.throws(() => streamList({ CHECKPOINT_STREAMS: "desk,Rail" }), /bad stream name/);
  assert.throws(() => streamList({ CHECKPOINT_STREAMS: "desk,desk" }), /twice/);
});

test("a stream with nothing on chain is { seq: 0, root: ZERO_ROOT }", () => {
  assert.equal(ZERO_ROOT, "0x" + "0".repeat(64));
  assert.deepEqual(streamEntry(0, null, () => { throw new Error("must not map seq 0"); }), { seq: 0, root: ZERO_ROOT });
  assert.deepEqual(streamEntry(5, "0xabc", (n) => n + 10), { seq: 15, root: "0xabc" });
});

function summaryFor(list, chainSeqs) {
  const streams = {};
  for (const s of list) streams[s] = streamEntry(chainSeqs[s] || 0, chainSeqs[s] ? "0x" + s.length.toString(16).padStart(64, "0") : null, (n) => n);
  return buildSummary({ chainId: 37332, registry: "0xREG", block: { number: 12, hash: "0xBLK" }, streams });
}

test("the summary lists exactly the configured streams in order", () => {
  const sum = summaryFor(streamList({}), { desk: 3, rail: 2 });
  assert.deepEqual(Object.keys(sum.streams), SIX);
  assert.deepEqual(sum.streams.keys, { seq: 0, root: ZERO_ROOT });
  assert.deepEqual(sum.streams.bundles, { seq: 0, root: ZERO_ROOT });
});

test("with CHECKPOINT_STREAMS=desk,rail,agents the summary keeps its original shape and key order", () => {
  const sum = summaryFor(streamList({ CHECKPOINT_STREAMS: "desk,rail,agents" }), { desk: 3, rail: 2, agents: 1 });
  assert.deepEqual(Object.keys(sum), ["chain", "chainId", "registry", "block", "blockHash", "streams"]);
  assert.deepEqual(Object.keys(sum.streams), ["desk", "rail", "agents"]);
  assert.deepEqual(sum, {
    chain: "UnyKorn Chain", chainId: 37332, registry: "0xREG", block: 12, blockHash: "0xBLK",
    streams: {
      desk: { seq: 3, root: "0x" + "4".padStart(64, "0") },
      rail: { seq: 2, root: "0x" + "4".padStart(64, "0") },
      agents: { seq: 1, root: "0x" + "6".padStart(64, "0") },
    },
  });
  // the exact preimage bytes of the pre-change job: same serialised text, so the digest does not move
  const legacy = '{"chain":"UnyKorn Chain","chainId":37332,"registry":"0xREG","block":12,"blockHash":"0xBLK","streams":{"desk":{"seq":3,"root":"0x' + "4".padStart(64, "0") + '"},"rail":{"seq":2,"root":"0x' + "4".padStart(64, "0") + '"},"agents":{"seq":1,"root":"0x' + "6".padStart(64, "0") + '"}}}';
  assert.equal(keccak256(toUtf8Bytes(JSON.stringify(sum))), keccak256(toUtf8Bytes(legacy)));
});

test("adding the new streams changes the digest, so a deployment that sets nothing starts a new preimage", () => {
  const three = summaryFor(streamList({ CHECKPOINT_STREAMS: "desk,rail,agents" }), { desk: 3, rail: 2, agents: 1 });
  const six = summaryFor(streamList({}), { desk: 3, rail: 2, agents: 1 });
  assert.notEqual(JSON.stringify(three), JSON.stringify(six));
});
