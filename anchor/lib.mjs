// Fingerprints and Merkle roots for UnyKorn Chain anchors. SHA-256 only; no personal data leaves as plain text.
import { createHash } from "node:crypto";

export function canonical(value) {
  if (value === null || typeof value !== "object") return JSON.stringify(value === undefined ? null : value);
  if (Array.isArray(value)) return "[" + value.map(canonical).join(",") + "]";
  return "{" + Object.keys(value).filter((k) => value[k] !== undefined).sort().map((k) => JSON.stringify(k) + ":" + canonical(value[k])).join(",") + "}";
}

export const sha256 = (data) => createHash("sha256").update(data).digest("hex");

export function leafOf(type, row) {
  return sha256("unykorn-leaf-v1:" + type + ":" + canonical(row));
}

// Pairwise SHA-256 over hex leaves, odd node carried up by duplication. Returns hex root.
export function merkleRoot(leaves) {
  if (!leaves.length) throw new Error("no leaves");
  let level = leaves.map((h) => Buffer.from(h, "hex"));
  while (level.length > 1) {
    const next = [];
    for (let i = 0; i < level.length; i += 2) {
      const a = level[i], b = level[i + 1] || level[i];
      next.push(createHash("sha256").update(Buffer.concat([a, b])).digest());
    }
    level = next;
  }
  return level[0].toString("hex");
}

export function merkleProof(leaves, index) {
  const proof = [];
  let level = leaves.map((h) => Buffer.from(h, "hex"));
  let i = index;
  while (level.length > 1) {
    const sib = i % 2 === 0 ? (level[i + 1] || level[i]) : level[i - 1];
    proof.push({ side: i % 2 === 0 ? "right" : "left", hash: sib.toString("hex") });
    const next = [];
    for (let j = 0; j < level.length; j += 2) {
      const a = level[j], b = level[j + 1] || level[j];
      next.push(createHash("sha256").update(Buffer.concat([a, b])).digest());
    }
    level = next;
    i = Math.floor(i / 2);
  }
  return proof;
}

export function verifyProof(leaf, proof, root) {
  let h = Buffer.from(leaf, "hex");
  for (const p of proof) {
    const s = Buffer.from(p.hash, "hex");
    h = createHash("sha256").update(p.side === "right" ? Buffer.concat([h, s]) : Buffer.concat([s, h])).digest();
  }
  return h.toString("hex") === root;
}

// Registry v2 (ADR-0006): a new AnchorRegistry restarts each stream at on-chain seq 1, and seq 1 is a seed that restates
// the old registry's latest root (old seq N). The desk keeps one continuous numbering per stream:
//   desk seq = N + on-chain seq - 1,   on-chain seq = desk seq - N + 1.
// base = { stream: N } for the v2 registry; empty or null for the old registry (seq passes through unchanged).
function baseOf(base, stream) {
  if (!base || base[stream] === undefined) return null;
  const n = base[stream];
  if (!Number.isInteger(n) || n < 1) throw new Error(`bad seq base for ${stream}`);
  return n;
}
export function deskSeq(base, stream, chainSeq) {
  if (!Number.isInteger(chainSeq) || chainSeq < 1) throw new Error("bad on-chain seq");
  const n = baseOf(base, stream);
  return n === null ? chainSeq : n + chainSeq - 1;
}
export function onchainSeq(base, stream, seq) {
  const n = baseOf(base, stream);
  if (n === null) return seq;
  if (!Number.isInteger(seq) || seq < n) throw new Error(`desk seq ${seq} is older than the v2 seed for ${stream}`);
  return seq - n + 1;
}

// Introducer network (brokers.unykorn.org): its receipts are a sha256 hash chain, so recording the current head on
// UnyKorn Chain commits to every earlier receipt without publishing any counterparty data. Returns null when the
// head has not moved; throws when the chain fails its own verification (record nothing, report it — HEARTH Rule 10).
export function brokersHeadRecord(v, state) {
  if (!v || v.verified !== true) throw new Error(`brokers receipt chain does not verify (broken at seq ${v && v.brokenAt ? v.brokenAt.seq : "?"})`);
  if (!Number.isInteger(v.length) || v.length < 0 || !/^[0-9a-f]{64}$/.test(String(v.head))) throw new Error("brokers verify response is malformed");
  if (v.length === 0 || (state && state.head === v.head)) return null;
  return {
    type: "receipt-head", id: `${v.length}@${v.head.slice(0, 16)}`, at: v.lastAt,
    row: { source: "rwa.unykorn.org/api/v1/receipts/verify", length: v.length, head: v.head, first_at: v.firstAt, last_at: v.lastAt },
  };
}
