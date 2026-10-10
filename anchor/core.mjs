// Shared plumbing for every UnyKorn Chain stream: write one batch to AnchorRegistry, then save the receipt on the desk.
// Runs on the Oracle rail host as systemd unit unykorn-anchor.timer (every 15 min) under user unykorn-anchor.
import { readFileSync, writeFileSync, existsSync, mkdirSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";
import { JsonRpcProvider, Wallet, Contract, id as keccakText } from "ethers";
import { leafOf, merkleRoot } from "./lib.mjs";

export const DESK = "https://desk.unykorn.org";
export const RPC = process.env.UNYKORN_RPC || "http://100.81.127.25:8545";
export const CONTRACT = "0x81d1a818140b91B59542F822C9cD9b3eBD4dCF46";
export const CHAIN_ID = 37332;

// Secrets: an encrypted keystore + its password file, and the desk machine key. Never logged, never on a command line.
const SECRETS = process.env.ANCHOR_SECRETS_DIR || join(homedir(), ".unykorn");
const KEYSTORE_FILE = process.env.ANCHOR_KEYSTORE || join(homedir(), ".foundry", "keystores", "unykorn-anchor");
const PASSWORD_FILE = join(SECRETS, "chain-anchor.pw");
const DESK_KEY = readFileSync(join(SECRETS, "desk-ingest.key"), "utf8").trim();
const STATE_DIR = process.env.ANCHOR_STATE_DIR || join(homedir(), ".unykorn");

const ABI = [
  "function anchor(bytes32 stream, bytes32 root, bytes32 prevRoot, uint64 count, uint64 firstRef, uint64 lastRef) returns (uint256)",
  "function latestRoot(bytes32 stream) view returns (bytes32)",
  "function seqOf(bytes32 stream) view returns (uint256)",
];

let _registry;
async function registry() {
  if (_registry) return _registry;
  const provider = new JsonRpcProvider(RPC, CHAIN_ID, { staticNetwork: true });
  const wallet = (await Wallet.fromEncryptedJson(readFileSync(KEYSTORE_FILE, "utf8"), readFileSync(PASSWORD_FILE, "utf8").trim())).connect(provider);
  _registry = new Contract(CONTRACT, ABI, wallet);
  return _registry;
}

export async function chainHeight() {
  const provider = new JsonRpcProvider(RPC, CHAIN_ID, { staticNetwork: true });
  return provider.getBlockNumber();
}

export async function desk(path, body) {
  const r = await fetch(DESK + path, {
    method: body ? "POST" : "GET",
    headers: { authorization: `Bearer ${DESK_KEY}`, "content-type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(60000),
  });
  const t = await r.text();
  if (!r.ok) throw new Error(`desk ${path} answered ${r.status}: ${t.slice(0, 200)}`);
  return JSON.parse(t);
}

export function loadState(name, fallback) {
  const f = join(STATE_DIR, `anchor-${name}-state.json`);
  return existsSync(f) ? JSON.parse(readFileSync(f, "utf8")) : fallback;
}
export function saveState(name, value) {
  mkdirSync(STATE_DIR, { recursive: true });
  writeFileSync(join(STATE_DIR, `anchor-${name}-state.json`), JSON.stringify(value));
}

// records: [{ type, id, at, row }] — row is what gets fingerprinted.
export async function anchorBatch(stream, records, nextCursor) {
  const reg = await registry();
  const leaves = records.map((r) => leafOf(r.type, r.row));
  const root = merkleRoot(leaves);
  const times = records.map((r) => Math.floor(Date.parse(r.at) / 1000)).filter(Number.isFinite);
  const now = Math.floor(Date.now() / 1000);
  const firstRef = times.length ? Math.min(...times) : now, lastRef = times.length ? Math.max(...times) : now;
  const streamId = keccakText(stream);
  const prev = await reg.latestRoot(streamId);
  let tx;
  try {
    tx = await reg.anchor(streamId, "0x" + root, prev, leaves.length, firstRef, lastRef, { gasPrice: 0, type: 0 });
  } catch (e) {
    throw new Error("anchor transaction refused: " + String(e && (e.shortMessage || e.message)).replace(/0x[0-9a-fA-F]{64}/g, "[hex]").slice(0, 300));
  }
  const receipt = await tx.wait(1, 60000);
  if (!receipt || receipt.status !== 1) throw new Error("anchor transaction failed");
  const seq = Number(await reg.seqOf(streamId));
  await desk("/api/ledger/anchored", {
    stream, seq, root, prev_root: prev.replace(/^0x/, ""), count: leaves.length,
    first_ref: firstRef, last_ref: lastRef, tx: receipt.hash, block: receipt.blockNumber, chain_id: CHAIN_ID, contract: CONTRACT,
    leaves: records.map((r, i) => ({ leaf: leaves[i], ref_type: r.type, ref_id: r.id })),
    next_cursor: nextCursor || null,
  });
  console.log(new Date().toISOString(), `${stream}: recorded ${leaves.length} as batch #${seq} in block ${receipt.blockNumber}`);
  return { seq, block: receipt.blockNumber, root };
}
