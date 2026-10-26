// Stream behaviour with every dependency injected: no chain, no desk, no network, no key files.
import { test } from "node:test";
import assert from "node:assert/strict";
import { makeStreams } from "./streams.mjs";

const RAIL = "https://rail.test";
const quiet = () => {};

function states(init = {}) {
  const m = new Map(Object.entries(init));
  return { m, loadState: (n, f) => (m.has(n) ? structuredClone(m.get(n)) : f), saveState: (n, v) => m.set(n, structuredClone(v)) };
}
// A rail whose /prove/keys/events behaves like the real one: from = events skipped, limit capped at 500.
function keyRail(seqs, { total } = {}) {
  const calls = [];
  const fetch = async (url) => {
    calls.push(String(url));
    const u = new URL(url);
    if (u.pathname !== "/prove/keys/events") return new Response("nope", { status: 404 });
    const from = Number(u.searchParams.get("from") || 0), limit = Math.min(500, Number(u.searchParams.get("limit") || 500));
    const events = seqs.slice(from, from + limit).map((seq) => ({ seq, kind: "enroll", role: "receipt", key_id: "k" + seq, sig_council: "ab" + seq, at: "2026-10-26T00:00:0" + (seq % 10) + "Z" }));
    return new Response(JSON.stringify({ from, limit, total: total ?? seqs.length, events }), { status: 200 });
  };
  return { fetch, calls };
}
function build({ fetch, st = states(), desk = async () => ({}) }) {
  const batches = [];
  const anchorBatch = async (stream, records, cursor) => { batches.push({ stream, records, cursor }); };
  const s = makeStreams({ fetch, anchorBatch, loadState: st.loadState, saveState: st.saveState, desk, RAIL, log: quiet });
  return { s, batches, st };
}

test("keysStream anchors new key events from the cursor and advances it", async () => {
  const { s, batches, st } = build({ fetch: keyRail([1, 2, 3]).fetch });
  await s.keysStream();
  assert.equal(batches.length, 1);
  assert.equal(batches[0].stream, "keys");
  assert.equal(batches[0].cursor, undefined);
  assert.deepEqual(batches[0].records.map((r) => [r.type, r.id]), [["key-event", "1"], ["key-event", "2"], ["key-event", "3"]]);
  assert.deepEqual(batches[0].records[1].row, { seq: 2, kind: "enroll", role: "receipt", key_id: "k2", sig_council: "ab2", at: "2026-10-26T00:00:02Z" });
  assert.equal(batches[0].records[1].at, "2026-10-26T00:00:02Z");
  assert.deepEqual(st.m.get("keys"), { next: 3 });
});

test("keysStream resumes after the cursor and does nothing when caught up", async () => {
  const r = keyRail([1, 2, 3, 4, 5]);
  const { s, batches, st } = build({ fetch: r.fetch, st: states({ keys: { next: 3 } }) });
  await s.keysStream();
  assert.deepEqual(batches[0].records.map((x) => x.id), ["4", "5"]);
  assert.match(r.calls[0], /from=3&limit=500/);
  assert.deepEqual(st.m.get("keys"), { next: 5 });
  await s.keysStream();
  assert.equal(batches.length, 1);
});

test("keysStream with an empty history writes nothing and leaves no state", async () => {
  const { s, batches, st } = build({ fetch: keyRail([]).fetch });
  await s.keysStream();
  assert.equal(batches.length, 0);
  assert.equal(st.m.has("keys"), false);
});

test("keysStream pages past 500 events and batches by 400", async () => {
  const seqs = Array.from({ length: 1203 }, (_, i) => i + 1);
  const { s, batches, st } = build({ fetch: keyRail(seqs).fetch });
  await s.keysStream();
  assert.deepEqual(batches.map((w) => w.records.length), [400, 400, 400, 3]);
  assert.deepEqual(batches.flatMap((w) => w.records.map((r) => Number(r.id))), seqs);
  assert.deepEqual(st.m.get("keys"), { next: 1203 });
});

test("keysStream refuses a non-contiguous seq", async () => {
  const { s, batches, st } = build({ fetch: keyRail([1, 3]).fetch });
  await assert.rejects(s.keysStream(), /non-contiguous/);
  assert.equal(batches.length, 0);
  assert.equal(st.m.has("keys"), false);
});

test("keysStream refuses a first event that is not cursor + 1", async () => {
  const wrongStart = async () => new Response(JSON.stringify({ total: 7, events: [{ seq: 5, at: "x" }] }), { status: 200 });
  const { s, batches, st } = build({ fetch: wrongStart, st: states({ keys: { next: 3 } }) });
  await assert.rejects(s.keysStream(), /non-contiguous/);
  assert.equal(batches.length, 0);
  assert.deepEqual(st.m.get("keys"), { next: 3 });
});

test("keysStream refuses when total is below the cursor", async () => {
  const { s, batches, st } = build({ fetch: keyRail([1, 2]).fetch, st: states({ keys: { next: 5 } }) });
  await assert.rejects(s.keysStream(), /below the recorded cursor/);
  assert.equal(batches.length, 0);
  assert.deepEqual(st.m.get("keys"), { next: 5 });
});

test("keysStream throws on a rail error and on a missing total", async () => {
  await assert.rejects(build({ fetch: async () => new Response("x", { status: 503 }) }).s.keysStream(), /answered 503/);
  await assert.rejects(build({ fetch: async () => new Response(JSON.stringify({ events: [] }), { status: 200 }) }).s.keysStream(), /below the recorded cursor/);
});

test("the cursor is not saved when the batch write fails", async () => {
  const st = states();
  const s = makeStreams({ fetch: keyRail([1, 2]).fetch, anchorBatch: async () => { throw new Error("anchor transaction refused"); }, loadState: st.loadState, saveState: st.saveState, desk: async () => ({}), RAIL, log: quiet });
  await assert.rejects(s.keysStream(), /refused/);
  assert.equal(st.m.has("keys"), false);
});

test("makeStreams returns the five streams the runner registers", () => {
  const { s } = build({ fetch: keyRail([]).fetch });
  assert.deepEqual(Object.keys(s).sort(), ["agentsStream", "brokersStream", "deskStream", "keysStream", "railStream"]);
});

test("deskStream sends pending records with the desk's cursor", async () => {
  const pending = { messages: [{ id: 7, at: "t1" }], benchmarks: [{ id: "b", updated_at: "t2" }], checkins: [{ week: "W1", at: "t3" }], next_cursor: { m: 7 } };
  const { s, batches } = build({ fetch, desk: async (p) => { assert.equal(p, "/api/ledger/pending"); return pending; } });
  await s.deskStream();
  assert.equal(batches[0].stream, "desk");
  assert.deepEqual(batches[0].records.map((r) => r.id), ["7", "b@t2", "W1@t3"]);
  assert.deepEqual(batches[0].cursor, { m: 7 });
});

test("railStream records unseen receipts oldest first and remembers them", async () => {
  const list = [
    { receipt_id: "r2", at: "2026-10-02T00:00:00Z", task: "t", rail: "x402", amount_usd: 1, payer_class: "agent" },
    { receipt_id: "r1", at: "2026-10-01T00:00:00Z", task: "t", rail: "mpp", amount_usd: 2, payer_class: "agent" },
    { receipt_id: "r0", at: "2026-09-30T00:00:00Z", task: "t", rail: "mpp", amount_usd: 3, payer_class: "agent" },
  ];
  const fetch = async () => new Response(JSON.stringify({ receipts: list, page: { total: 3 } }), { status: 200 });
  const { s, batches, st } = build({ fetch, st: states({ rail: { seen: ["r2"] } }) });
  await s.railStream();
  assert.equal(batches[0].stream, "rail");
  assert.deepEqual(batches[0].records.map((r) => r.id), ["r0", "r1"]);
  assert.deepEqual(st.m.get("rail").seen.sort(), ["r0", "r1", "r2"]);
});

test("agentsStream records only cards whose hash changed", async () => {
  const fetch = async (url) => String(url).endsWith("/agents")
    ? new Response('<a href="/agents/alpha">a</a><a href="/agents/desk">d</a>', { status: 200 })
    : new Response(JSON.stringify({ name: "alpha" }), { status: 200 });
  const a = build({ fetch });
  await a.s.agentsStream();
  assert.deepEqual(a.batches[0].records.map((r) => r.type), ["agent-card"]);
  await a.s.agentsStream();
  assert.equal(a.batches.length, 1);
});

test("brokersStream records the head once and not again while it is unchanged", async () => {
  const head = "ab".repeat(32);
  const fetch = async () => new Response(JSON.stringify({ verified: true, length: 4, head, firstAt: "2026-10-01T00:00:00Z", lastAt: "2026-10-02T00:00:00Z" }), { status: 200 });
  const a = build({ fetch });
  await a.s.brokersStream();
  assert.equal(a.batches[0].stream, "brokers");
  assert.deepEqual(a.st.m.get("brokers"), { head, length: 4 });
  await a.s.brokersStream();
  assert.equal(a.batches.length, 1);
  await assert.rejects(build({ fetch: async () => new Response(JSON.stringify({ verified: false }), { status: 200 }) }).s.brokersStream(), /does not verify/);
});
