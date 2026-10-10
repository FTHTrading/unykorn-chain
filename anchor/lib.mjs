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
