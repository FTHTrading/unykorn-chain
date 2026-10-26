// The preimage of the daily Base checkpoint, kept free of chain and wallet code so it can be tested on its own.
// The digest is keccak256 of JSON.stringify(summary), so key order here is part of the format.
export const ZERO_ROOT = "0x" + "00".repeat(32);
export const DEFAULT_STREAMS = ["desk", "rail", "agents", "brokers", "keys", "bundles"];

// CHECKPOINT_STREAMS = comma list, trimmed; unset or blank means the default six. Order is kept: it is the digest order.
export function streamList(env = process.env) {
  const raw = env.CHECKPOINT_STREAMS;
  if (raw === undefined || String(raw).trim() === "") return [...DEFAULT_STREAMS];
  const names = String(raw).split(",").map((s) => s.trim());
  for (const n of names) if (!/^[a-z0-9][a-z0-9-]*$/.test(n)) throw new Error(`CHECKPOINT_STREAMS has a bad stream name: ${JSON.stringify(n)}`);
  if (new Set(names).size !== names.length) throw new Error("CHECKPOINT_STREAMS lists a stream twice");
  return names;
}

// A stream with nothing on chain yet is still part of the digest, as { seq: 0, root: ZERO_ROOT }, so the shape of the
// preimage does not change when its first batch lands. mapSeq turns the on-chain seq into the desk's numbering (ADR-0006).
export function streamEntry(chainSeq, latestRoot, mapSeq) {
  return chainSeq ? { seq: mapSeq(chainSeq), root: latestRoot } : { seq: 0, root: ZERO_ROOT };
}

export function buildSummary({ chainId, registry, block, streams }) {
  return { chain: "UnyKorn Chain", chainId, registry, block: block.number, blockHash: block.hash, streams };
}
