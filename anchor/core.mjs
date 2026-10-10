// Shared plumbing for every UnyKorn Chain stream: write one batch to AnchorRegistry, then save the receipt on the desk.
import { execFileSync } from "node:child_process";
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";
import { leafOf, merkleRoot } from "./lib.mjs";

export const DESK = "https://desk.unykorn.org";
export const RPC = process.env.UNYKORN_RPC || "http://100.81.127.25:8545"; // validators run on the Oracle rail host since 2026-10-10
export const CONTRACT = "0x81d1a818140b91B59542F822C9cD9b3eBD4dCF46";
export const CHAIN_ID = 37332;
const ACCOUNT = "unykorn-anchor"; // Foundry keystore in ~/.foundry/keystores
const PASSWORD_FILE = join(homedir(), ".unykorn", "chain-anchor.pw");
const KEY = readFileSync(join(homedir(), ".unykorn", "desk-ingest.key"), "utf8").trim();

// Errors report stderr only (hex scrubbed), never the argument list.
export function cast(args) {
  try {
    return execFileSync("cast", args, { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"], env: { ...process.env, FOUNDRY_DISABLE_NIGHTLY_WARNING: "1" } }).trim();
  } catch (e) {
    throw new Error("cast failed: " + String((e && e.stderr) || "").replace(/0x[0-9a-fA-F]{64}/g, "[hex]").slice(0, 600));
  }
}

export async function desk(path, body) {
  const r = await fetch(DESK + path, {
    method: body ? "POST" : "GET",
    headers: { authorization: `Bearer ${KEY}`, "content-type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(60000),
  });
  const t = await r.text();
  if (!r.ok) throw new Error(`desk ${path} answered ${r.status}: ${t.slice(0, 200)}`);
  return JSON.parse(t);
}

export function loadState(name, fallback) {
  const f = join(homedir(), ".unykorn", `anchor-${name}-state.json`);
  return existsSync(f) ? JSON.parse(readFileSync(f, "utf8")) : fallback;
}
export function saveState(name, value) {
  writeFileSync(join(homedir(), ".unykorn", `anchor-${name}-state.json`), JSON.stringify(value));
}

// records: [{ type, id, at, row }] — row is what gets fingerprinted.
export async function anchorBatch(stream, records, nextCursor) {
  const leaves = records.map((r) => leafOf(r.type, r.row));
  const root = merkleRoot(leaves);
  const times = records.map((r) => Math.floor(Date.parse(r.at) / 1000)).filter(Number.isFinite);
  const now = Math.floor(Date.now() / 1000);
  const firstRef = times.length ? Math.min(...times) : now, lastRef = times.length ? Math.max(...times) : now;
  const streamId = cast(["keccak", stream]);
  const prev = cast(["call", CONTRACT, "latestRoot(bytes32)(bytes32)", streamId, "--rpc-url", RPC]);
  const receipt = JSON.parse(cast(["send", CONTRACT, "anchor(bytes32,bytes32,bytes32,uint64,uint64,uint64)(uint256)",
    streamId, "0x" + root, prev, String(leaves.length), String(firstRef), String(lastRef),
    "--rpc-url", RPC, "--account", ACCOUNT, "--password-file", PASSWORD_FILE, "--legacy", "--gas-price", "0", "--json"]));
  if (!["0x1", 1, "1"].includes(receipt.status)) throw new Error("anchor transaction failed");
  const seq = Number(cast(["call", CONTRACT, "seqOf(bytes32)(uint256)", streamId, "--rpc-url", RPC]).split(" ")[0]);
  const block = Number(receipt.blockNumber);
  await desk("/api/ledger/anchored", {
    stream, seq, root, prev_root: prev.replace(/^0x/, ""), count: leaves.length,
    first_ref: firstRef, last_ref: lastRef, tx: receipt.transactionHash, block, chain_id: CHAIN_ID, contract: CONTRACT,
    leaves: records.map((r, i) => ({ leaf: leaves[i], ref_type: r.type, ref_id: r.id })),
    next_cursor: nextCursor || null,
  });
  console.log(new Date().toISOString(), `${stream}: recorded ${leaves.length} as batch #${seq} in block ${block}`);
  return { seq, block, root };
}
