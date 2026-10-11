// ADR-0006: deploy AnchorRegistry v2 (Ownable2Step build) and seed each stream with the v1 registry's latest anchor,
// so the hash chain continues: v2 seq 1 = v1 seq N (same root, prevRoot 0, same count/refs). Nothing is posted to the desk.
// The v1 registry is only read. Stop unykorn-anchor.timer before running, so v1 does not move during the cutover.
//
//   node deploy-registry-v2.mjs --dry-run      read v1 and print the plan, send nothing
//   node deploy-registry-v2.mjs                deploy + seed + verify, print {registry, seq_base, ...}
//
// Env: UNYKORN_RPC, ANCHOR_KEYSTORE, ANCHOR_SECRETS_DIR (chain-anchor.pw), V1_REGISTRY (default: the live v1 address),
//      REGISTRY_ARTIFACT (forge JSON; default ../contracts/out/AnchorRegistry.sol/AnchorRegistry.json), CHAIN_ID.
// The key is read from the encrypted keystore inside this process only; it is never printed or passed on a command line.
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { JsonRpcProvider, Wallet, Contract, ContractFactory, id as keccakText } from "ethers";

const here = dirname(fileURLToPath(import.meta.url));
const RPC = process.env.UNYKORN_RPC || "http://100.81.127.25:8545";
const CHAIN_ID = Number(process.env.CHAIN_ID || 37332);
const V1 = process.env.V1_REGISTRY || "0x81d1a818140b91B59542F822C9cD9b3eBD4dCF46";
const ARTIFACT = process.env.REGISTRY_ARTIFACT || join(here, "..", "contracts", "out", "AnchorRegistry.sol", "AnchorRegistry.json");
const STREAMS = ["desk", "rail", "agents"];
const dry = process.argv.includes("--dry-run");
const txo = CHAIN_ID === 37332 ? { gasPrice: 0, type: 0 } : {};

const ABI = [
  "function anchor(bytes32,bytes32,bytes32,uint64,uint64,uint64) returns (uint256)",
  "function latestRoot(bytes32) view returns (bytes32)",
  "function seqOf(bytes32) view returns (uint256)",
  "function getAnchor(bytes32,uint256) view returns (tuple(bytes32 root, bytes32 prevRoot, uint64 count, uint64 firstRef, uint64 lastRef, uint64 at))",
  "function owner() view returns (address)",
  "function isWriter(address) view returns (bool)",
];

const provider = new JsonRpcProvider(RPC, CHAIN_ID, { staticNetwork: true });
const v1 = new Contract(V1, ABI, provider);

async function readV1() {
  const out = {};
  for (const s of STREAMS) {
    const id = keccakText(s);
    const n = Number(await v1.seqOf(id));
    if (n < 1) throw new Error(`v1 stream ${s} is empty; nothing to seed`);
    const a = await v1.getAnchor(id, n);
    const latest = await v1.latestRoot(id);
    if (a.root !== latest) throw new Error(`v1 ${s}: getAnchor(N).root != latestRoot`);
    out[s] = { id, n, root: a.root, count: a.count, firstRef: a.firstRef, lastRef: a.lastRef };
  }
  return out;
}

const before = await readV1();
const plan = Object.fromEntries(STREAMS.map((s) => [s, { v1_seq: before[s].n, root: before[s].root, count: Number(before[s].count) }]));
if (dry) { console.log(JSON.stringify({ dry_run: true, v1: V1, block: await provider.getBlockNumber(), plan }, null, 1)); process.exit(0); }

const secrets = process.env.ANCHOR_SECRETS_DIR;
if (!secrets || !process.env.ANCHOR_KEYSTORE) throw new Error("set ANCHOR_KEYSTORE and ANCHOR_SECRETS_DIR");
const wallet = (await Wallet.fromEncryptedJson(readFileSync(process.env.ANCHOR_KEYSTORE, "utf8"), readFileSync(join(secrets, "chain-anchor.pw"), "utf8").trim())).connect(provider);
if (!(await v1.isWriter(wallet.address))) throw new Error("this key is not a v1 writer; refusing (wrong keystore?)");

const art = JSON.parse(readFileSync(ARTIFACT, "utf8"));
const factory = new ContractFactory(art.abi, art.bytecode.object || art.bytecode, wallet);
let v2;
try {
  v2 = await factory.deploy(wallet.address, txo);
  await v2.waitForDeployment();
} catch (e) {
  throw new Error("deploy refused: " + String(e && (e.shortMessage || e.message)).replace(/0x[0-9a-fA-F]{64}/g, "[hex]").slice(0, 300));
}
const addr = await v2.getAddress();
const deployTx = v2.deploymentTransaction();
const reg = new Contract(addr, ABI, wallet);
const seeds = {};
for (const s of STREAMS) {
  const b = before[s];
  const tx = await reg.anchor(b.id, b.root, "0x" + "0".repeat(64), b.count, b.firstRef, b.lastRef, txo);
  const rc = await tx.wait(1, 60000);
  if (!rc || rc.status !== 1) throw new Error(`seed ${s} failed`);
  seeds[s] = { tx: rc.hash, block: rc.blockNumber };
}

// Verify: v2 latest root == v1 latest root, v2 seq == 1, v1 did not move during the cutover, owner/writer as expected.
const after = await readV1();
const checks = {};
for (const s of STREAMS) {
  checks[s] = {
    v2_seq_is_1: Number(await reg.seqOf(before[s].id)) === 1,
    v2_root_eq_v1_root: (await reg.latestRoot(before[s].id)) === before[s].root,
    v1_unchanged: after[s].n === before[s].n && after[s].root === before[s].root,
  };
}
checks.owner_is_deployer = (await reg.owner()) === wallet.address;
checks.writer_is_deployer = await reg.isWriter(wallet.address);
const ok = STREAMS.every((s) => Object.values(checks[s]).every(Boolean)) && checks.owner_is_deployer && checks.writer_is_deployer;
console.log(JSON.stringify({ ok, registry: addr, deploy_tx: deployTx && deployTx.hash, owner: wallet.address,
  seq_base: Object.fromEntries(STREAMS.map((s) => [s, before[s].n])), plan, seeds, checks }, null, 1));
process.exitCode = ok ? 0 : 2;
