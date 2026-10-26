// Every 15 minutes: record new desk activity, new x402/MPP payment receipts, changed ERC-8004 agent cards, the
// introducer network's receipt-chain head and signing-key events on UnyKorn Chain. The streams live in streams.mjs.
import { anchorBatch, desk, loadState, saveState, chainHeight } from "./core.mjs";
import { makeStreams } from "./streams.mjs";

const RAIL = "https://twin.unykorn.org";

const streams = makeStreams({ fetch, anchorBatch, loadState, saveState, desk, RAIL });

const failed = [];
for (const [name, fn] of [["desk", streams.deskStream], ["rail", streams.railStream], ["agents", streams.agentsStream], ["brokers", streams.brokersStream], ["keys", streams.keysStream]]) {
  try { await fn(); } catch (e) { failed.push(name); console.error(new Date().toISOString(), `${name} stream failed: ${e.message}`); }
}
// Heartbeat: lets the desk (and the AWS watchdog through /api/chain-health) alarm if blocks stop or recording fails.
try {
  const height = await chainHeight();
  await desk("/api/ledger/heartbeat", { height, failed });
  console.log(new Date().toISOString(), `heartbeat: block ${height}${failed.length ? ", failed: " + failed.join(",") : ""}`);
} catch (e) { failed.push("heartbeat"); console.error(new Date().toISOString(), `heartbeat failed: ${e.message}`); }
process.exitCode = failed.length ? 1 : 0;
