// Every 15 minutes: record new desk activity, new x402/MPP payment receipts, changed ERC-8004 agent cards and the
// introducer network's receipt-chain head on UnyKorn Chain.
import { anchorBatch, desk, loadState, saveState, chainHeight } from "./core.mjs";
import { sha256, canonical, brokersHeadRecord } from "./lib.mjs";

const RAIL = "https://twin.unykorn.org";
const BATCH = 400;
const BROKERS_VERIFY = "https://rwa.unykorn.org/api/v1/receipts/verify";

async function deskStream() {
  const p = await desk("/api/ledger/pending");
  const records = [
    ...p.messages.map((r) => ({ type: "message", id: String(r.id), at: r.at, row: r })),
    ...p.benchmarks.map((r) => ({ type: "benchmark", id: r.id + "@" + r.updated_at, at: r.updated_at, row: r })),
    ...p.checkins.map((r) => ({ type: "checkin", id: r.week + "@" + r.at, at: r.at, row: r })),
  ];
  if (!records.length) return console.log(new Date().toISOString(), "desk: nothing new");
  await anchorBatch("desk", records, p.next_cursor);
}

// Payment receipts from the live rail (x402 and MPP settle into the same signed receipt ledger).
async function railStream() {
  const state = loadState("rail", { seen: [] });
  const seen = new Set(state.seen);
  // Read the whole list every run: the rail's paging order is not stable between requests,
  // so stopping at the first known receipt can skip some. Dedupe by receipt id.
  const all = new Map();
  let total = 0;
  for (let offset = 0; ; offset += 500) {
    const r = await fetch(`${RAIL}/receipts?limit=500&offset=${offset}`, { signal: AbortSignal.timeout(30000) });
    if (!r.ok) throw new Error(`rail receipts answered ${r.status}`);
    const page = await r.json();
    total = page.page ? page.page.total : total;
    const list = page.receipts || [];
    for (const x of list) {
      // "check" payments are listed without a receipt_id: give them a stable id from their own fields.
      const id = x.receipt_id || "check-" + sha256(canonical({ task: x.task, at: x.at, amount_usd: x.amount_usd, rail: x.rail })).slice(0, 16);
      if (!all.has(id)) all.set(id, { ...x, receipt_id: id });
    }
    if (list.length < 500) break;
  }
  const fresh = [...all.values()].filter((x) => !seen.has(x.receipt_id));
  console.log(new Date().toISOString(), `rail: ${all.size} distinct receipts listed (rail reports ${total}), ${seen.size} already on chain`);
  if (!fresh.length) return console.log(new Date().toISOString(), "rail: nothing new");
  fresh.sort((a, b) => (a.at < b.at ? -1 : a.at > b.at ? 1 : 0));
  for (let i = 0; i < fresh.length; i += BATCH) {
    const chunk = fresh.slice(i, i + BATCH);
    // Stable fields only: the public list shortens payer addresses for display.
    const records = chunk.map((x) => ({
      type: "receipt", id: x.receipt_id, at: x.at,
      row: { receipt_id: x.receipt_id, at: x.at, task: x.task, rail: x.rail, amount_usd: x.amount_usd, tx_hash: x.tx_hash || null, settled_by: x.settled_by || null, payer_class: x.payer_class, result_sha256: x.result_sha256 || null, signature_key_id: x.signature_key_id || null },
    }));
    await anchorBatch("rail", records);
    chunk.forEach((x) => seen.add(x.receipt_id));
    saveState("rail", { seen: [...seen] });
  }
}

// ERC-8004 agent ID cards: record each card when it first appears or changes.
async function agentsStream() {
  const html = await (await fetch(`${RAIL}/agents`, { signal: AbortSignal.timeout(30000) })).text();
  const names = [...new Set([...html.matchAll(/href="\/agents\/([a-z0-9-]+)"/g)].map((m) => m[1]))].filter((n) => !["desk", "pick"].includes(n));
  const state = loadState("agents", { hashes: {} });
  const records = [];
  for (const name of names) {
    const r = await fetch(`${RAIL}/agents/${name}/registration.json`, { signal: AbortSignal.timeout(20000) });
    if (!r.ok) continue;
    const card = await r.json();
    const h = sha256(canonical(card));
    if (state.hashes[name] === h) continue;
    records.push({ type: "agent-card", id: `${name}@${h.slice(0, 16)}`, at: new Date().toISOString(), row: { name, card_sha256: h, card } });
    state.hashes[name] = h;
  }
  if (!records.length) return console.log(new Date().toISOString(), "agents: no card changes");
  await anchorBatch("agents", records);
  saveState("agents", state);
}

// Introducer network: record the verified head of its receipt hash chain whenever it moves.
async function brokersStream() {
  const r = await fetch(BROKERS_VERIFY, { signal: AbortSignal.timeout(30000) });
  if (!r.ok) throw new Error(`brokers verify answered ${r.status}`);
  const state = loadState("brokers", {});
  const rec = brokersHeadRecord(await r.json(), state);
  if (!rec) return console.log(new Date().toISOString(), "brokers: head unchanged");
  await anchorBatch("brokers", [rec]);
  saveState("brokers", { head: rec.row.head, length: rec.row.length });
}

const failed = [];
for (const [name, fn] of [["desk", deskStream], ["rail", railStream], ["agents", agentsStream], ["brokers", brokersStream]]) {
  try { await fn(); } catch (e) { failed.push(name); console.error(new Date().toISOString(), `${name} stream failed: ${e.message}`); }
}
// Heartbeat: lets the desk (and the AWS watchdog through /api/chain-health) alarm if blocks stop or recording fails.
try {
  const height = await chainHeight();
  await desk("/api/ledger/heartbeat", { height, failed });
  console.log(new Date().toISOString(), `heartbeat: block ${height}${failed.length ? ", failed: " + failed.join(",") : ""}`);
} catch (e) { failed.push("heartbeat"); console.error(new Date().toISOString(), `heartbeat failed: ${e.message}`); }
process.exitCode = failed.length ? 1 : 0;
