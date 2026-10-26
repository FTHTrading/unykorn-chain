// Daily public checkpoint: write a 32-byte digest of UnyKorn Chain's state to Base mainnet, so anyone can check
// later that the chain was not rewritten. The digest covers chainId, block number, block hash and the latest root of
// every stream. One zero-value transaction from a dedicated checkpoint wallet to itself (no contract, no tokens).
// Funded and approved by Kevan 2026-10-10 ($2 of ETH on Base). Runs daily on the Oracle host. --dry-run shows digest and cost only.
import { readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";
import { JsonRpcProvider, Wallet, Contract, id as keccakText, keccak256, toUtf8Bytes, formatEther } from "ethers";
import { desk, CONTRACT, SEQ_BASE } from "./core.mjs";
import { deskSeq } from "./lib.mjs";
import { streamList, streamEntry, buildSummary } from "./checkpoint-summary.mjs";

const UNY_RPC = process.env.UNYKORN_RPC || "http://100.81.127.25:8545";
const BASE_RPC = process.env.BASE_RPC || "https://mainnet.base.org";
const REGISTRY = CONTRACT;
const KEYSTORE = process.env.CHECKPOINT_KEYSTORE || join(homedir(), ".unykorn", "base-checkpoint.keystore.json");
const PASSWORD = process.env.CHECKPOINT_PASSWORD_FILE || join(homedir(), ".unykorn", "base-checkpoint.pw");
const dry = process.argv.includes("--dry-run");

const uny = new JsonRpcProvider(UNY_RPC, 37332, { staticNetwork: true });
const reg = new Contract(REGISTRY, ["function latestRoot(bytes32) view returns (bytes32)", "function seqOf(bytes32) view returns (uint256)"], uny);
const block = await uny.getBlock("latest");
const streams = {};
// seq = the desk's continuous numbering (ADR-0006); same as the on-chain seq for the v1 registry.
// Streams come from CHECKPOINT_STREAMS (default desk,rail,agents,brokers,keys,bundles); one with nothing on chain yet is { seq: 0, root: 0x00..00 }.
for (const s of streamList(process.env)) {
  const chainSeq = Number(await reg.seqOf(keccakText(s)));
  streams[s] = streamEntry(chainSeq, chainSeq ? await reg.latestRoot(keccakText(s)) : null, (n) => deskSeq(SEQ_BASE, s, n));
}
const summary = buildSummary({ chainId: 37332, registry: REGISTRY, block, streams });
const canonical = JSON.stringify(summary);
const digest = keccak256(toUtf8Bytes(canonical));
// calldata: "UNYKORN1" marker (8 bytes) + digest (32 bytes) + block number (8 bytes)
const data = "0x" + Buffer.from("UNYKORN1").toString("hex") + digest.slice(2) + block.number.toString(16).padStart(16, "0");

const base = new JsonRpcProvider(BASE_RPC, 8453, { staticNetwork: true });
const wallet = (await Wallet.fromEncryptedJson(readFileSync(KEYSTORE, "utf8"), readFileSync(PASSWORD, "utf8").trim())).connect(base);
const fee = await base.getFeeData();
const gas = await base.estimateGas({ from: wallet.address, to: wallet.address, value: 0, data });
const maxCost = gas * (fee.maxFeePerGas || fee.gasPrice);
const balance = await base.getBalance(wallet.address);
console.log(JSON.stringify({ wallet: wallet.address, block: block.number, digest, gas: gas.toString(), max_cost_eth: formatEther(maxCost), balance_eth: formatEther(balance) }));
if (dry) process.exit(0);
if (balance < maxCost) throw new Error("checkpoint wallet has too little ETH on Base");
const tx = await wallet.sendTransaction({ to: wallet.address, value: 0, data, gasLimit: gas + 5000n });
const receipt = await tx.wait(1, 120000);
console.log(new Date().toISOString(), `checkpoint on Base: block ${block.number} digest ${digest} tx ${receipt.hash}`);
// Publish the preimage so anyone can recompute the digest and compare it with the Base transaction.
await desk("/api/ledger/checkpoint", { block: block.number, block_hash: block.hash, digest, summary: canonical, base_tx: receipt.hash, base_block: receipt.blockNumber });
