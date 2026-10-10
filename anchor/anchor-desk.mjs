// Records new UnyKorn Desk activity on UnyKorn Chain: fingerprints → Merkle root → AnchorRegistry.anchor().
// Runs every 15 minutes. Only hashes go on chain; the desk keeps the leaf list so any record can be proven later.
// The desk is reached over HTTPS with the machine key; nothing from the desk is ever put on a command line.
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";
import { leafOf, merkleRoot } from "./lib.mjs";

const DESK = "https://desk.unykorn.org";
const RPC = process.env.UNYKORN_RPC || "http://127.0.0.1:8545";
const CONTRACT = "0x81d1a818140b91B59542F822C9cD9b3eBD4dCF46";
const CHAIN_ID = 37332;
const STREAM = "desk";
const ACCOUNT = "unykorn-anchor"; // Foundry keystore in ~/.foundry/keystores
const PASSWORD_FILE = join(homedir(), ".unykorn", "chain-anchor.pw");
const KEY = readFileSync(join(homedir(), ".unykorn", "desk-ingest.key"), "utf8").trim();

// Errors report stderr only (hex scrubbed), never the argument list.
function cast(args) {
  try {
    return execFileSync("cast", args, { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"], env: { ...process.env, FOUNDRY_DISABLE_NIGHTLY_WARNING: "1" } }).trim();
  } catch (e) {
    throw new Error("cast failed: " + String((e && e.stderr) || "").replace(/0x[0-9a-fA-F]{64}/g, "[hex]").slice(0, 600));
  }
}

async function desk(path, body) {
  const r = await fetch(DESK + path, {
    method: body ? "POST" : "GET",
    headers: { authorization: `Bearer ${KEY}`, "content-type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(30000),
  });
  const t = await r.text();
  if (!r.ok) throw new Error(`desk ${path} answered ${r.status}: ${t.slice(0, 200)}`);
  return JSON.parse(t);
}

const p = await desk("/api/ledger/pending");
const records = [
  ...p.messages.map((r) => ({ type: "message", id: String(r.id), at: r.at, row: r })),
  ...p.benchmarks.map((r) => ({ type: "benchmark", id: r.id + "@" + r.updated_at, at: r.updated_at, row: r })),
  ...p.checkins.map((r) => ({ type: "checkin", id: r.week + "@" + r.at, at: r.at, row: r })),
];
if (!records.length) {
  console.log(new Date().toISOString(), "nothing new to record");
} else {

const leaves = records.map((r) => leafOf(r.type, r.row));
const root = merkleRoot(leaves);
const times = records.map((r) => Math.floor(Date.parse(r.at) / 1000)).filter(Number.isFinite);
if (!times.length) throw new Error("records carry no valid timestamps");
const firstRef = Math.min(...times), lastRef = Math.max(...times);

const streamId = cast(["keccak", STREAM]);
const prev = cast(["call", CONTRACT, "latestRoot(bytes32)(bytes32)", streamId, "--rpc-url", RPC]);
const receipt = JSON.parse(cast(["send", CONTRACT, "anchor(bytes32,bytes32,bytes32,uint64,uint64,uint64)(uint256)",
  streamId, "0x" + root, prev, String(leaves.length), String(firstRef), String(lastRef),
  "--rpc-url", RPC, "--account", ACCOUNT, "--password-file", PASSWORD_FILE, "--legacy", "--gas-price", "0", "--json"]));
if (!["0x1", 1, "1"].includes(receipt.status)) throw new Error("anchor transaction failed");
const seq = Number(cast(["call", CONTRACT, "seqOf(bytes32)(uint256)", streamId, "--rpc-url", RPC]).split(" ")[0]);

await desk("/api/ledger/anchored", {
  stream: STREAM, seq, root, prev_root: prev.replace(/^0x/, ""), count: leaves.length,
  first_ref: firstRef, last_ref: lastRef, tx: receipt.transactionHash, block: Number(receipt.blockNumber),
  chain_id: CHAIN_ID, contract: CONTRACT,
  leaves: records.map((r, i) => ({ leaf: leaves[i], ref_type: r.type, ref_id: r.id })),
  next_cursor: p.next_cursor,
});
console.log(new Date().toISOString(), `recorded ${leaves.length} records as desk batch #${seq} in block ${Number(receipt.blockNumber)} (tx ${receipt.transactionHash})`);
}
