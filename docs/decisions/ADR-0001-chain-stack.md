# ADR-0001: UnyKorn Chain stack — Hyperledger Besu, QBFT, EVM

- **Status:** Proposed (Kevan approved building a new chain, 2026-10-10)
- **Date:** 2026-10-10
- **Deciders:** Kevan, Claude (Operator)
- **Scope:** Cross-cutting

## Context
Kevan wants one real blockchain that records everything UnyKorn does (payments, agent actions, approvals,
call logs, company records) with a private side and a public side, and that can later support raising money.

What exists (checked 2026-10-10):
- Apostle Chain 7332 (`apostle-chain-real`, ~2.1K LOC Rust, 0 tests per the Aug 2026 audit) runs on the Oracle
  rail behind rpc.unykorn.org but reports `height 0` — nothing recorded. A laptop placeholder still serves
  apostle.unykorn.org.
- Chain IDs 7331 and 7332 are already registered publicly by other projects (notes, 2026-10-01).
- Payments settle in USDC on Base; agent identities are ERC-8004 on Base.

## Decision
Build **UnyKorn Chain** on **Hyperledger Besu** (Apache-2.0, run in production by enterprises and public networks)
with **QBFT** proof-of-authority consensus and the **EVM**:

- 4 validators to start (QBFT tolerates 1 faulty validator out of 4), 2-second blocks, immediate finality.
- Permissioned writes: only UnyKorn's validators produce blocks; node allowlist on the private side.
- Records go on chain as **SHA-256 fingerprints + non-personal metadata** through an `AnchorRegistry` contract.
  Personal data and documents stay off chain.
- **Public side:** an open read-only explorer (Blockscout) plus a periodic anchor of the latest block hash to Base,
  so anyone can verify the chain has not been rewritten.
- EVM compatibility means existing standards work unchanged: ERC-8004 agent identity, and ERC-3643 permissioned
  tokens if UnyKorn later raises money (only after counsel approves the offering structure).
- New, unclaimed chain ID chosen before any public launch (devnet uses 37332, to be confirmed against
  ethereum-lists/chains).

## Justification
ANVIL Part I-8 ("boring where load-bearing"): consensus is not UnyKorn's edge, so we use a proven engine instead of
hand-rolled consensus with no tests. Besu gives finality, permissioning, a mature explorer, EVM tooling and
standards for identity and regulated tokens on day one.

## Alternatives considered
- **Keep Apostle Chain as-is** — rejected for now: no tests, height 0, unknown persistence. Its brand and agent
  ideas can move onto UnyKorn Chain (the network can be named Apostle if Kevan prefers).
- **Cosmos SDK / Substrate** — more flexible, far more engineering and operations for the same outcome.
- **An L2 rollup (OP Stack)** — public by design and depends on Ethereum gas; weaker fit for private records.

## Consequences
- Running 4 validators 24/7 costs money (servers + storage); the exact monthly figure is confirmed from AWS pricing
  before launch and goes to Kevan for approval.
- Single-region hosting halts block production if that region fails; a second provider (Oracle) is added as a
  backup node, and validator spread is revisited once traffic justifies it.
- Fundraising tokens are designed but **not issued** until counsel signs off (FORGE claims=REGULATED, chain=ISSUE).
