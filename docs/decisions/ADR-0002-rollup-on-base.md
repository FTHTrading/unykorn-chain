# ADR-0002: UnyKorn Chain becomes an OP Stack rollup settling on Base

- **Status:** Accepted (build); mainnet deployment gated on a separate go from Kevan with an exact cost
- **Date:** 2026-10-10
- **Deciders:** Kevan, Claude (Operator)
- **Scope:** Cross-cutting
- **Supersedes in part:** ADR-0001 (Besu QBFT remains the record chain until migration)

## Context
Kevan, 2026-10-10: "I want to decentralize blockchain ... I need something with some value." Then: "Counsel has already
approved, so move forward ... Run it on Base then. And set it up."

The ADR-0001 chain (Besu QBFT, 4 validators, all run by UnyKorn on one Oracle host) is a company chain of record with a
daily Base checkpoint. It is not decentralized: one operator, one server, closed writes.

## Decision
Build UnyKorn Chain as an **OP Stack rollup whose parent (settlement) chain is Base**:
- EVM-equivalent; OP Stack software (MIT licence), the same stack Base runs.
- Transactions are batched to Base; output roots are posted to Base; deposits and forced inclusion go through Base.
- Launch at **Stage 0** (L2BEAT terms): UnyKorn runs the sequencer, proposer and challenger. Path to Stage 1 (permissionless
  challenges) is a tracked milestone, not a launch claim.
- Order: Base Sepolia testnet first ($0, end-to-end tests of deposit, transaction, withdrawal), then Base mainnet after an
  exact cost and an explicit go (chain=ISSUE, one-way door).
- The existing record streams (rail receipts, agent cards, desk, checkpoints) migrate to the rollup after mainnet; the Besu
  chain keeps running until then.

## Claims (FORGE claims gate)
Approved wording (accurate at Stage 0): "UnyKorn Chain is an OP Stack rollup that settles on Base. Its history and
withdrawals are anchored to Base; anyone can force a transaction through Base. UnyKorn runs the sequencer today (Stage 0)."
Forbidden until true: "fully decentralized", "trustless", "Stage 1/2", "immutable", "tamper-proof".

## Token
Kevan states counsel has approved (2026-10-10). The written approval must be filed in `.forge/founder-flags.md` (F-T1)
before any token contract is deployed, minted, sold or announced; the token's terms must match the approval verbatim.

## Alternatives considered
- **Arbitrum Orbit L3 on Base** — rejected: chains settling outside Arbitrum One/Nova owe a revenue share under the
  Arbitrum Expansion Program (UNVERIFIED current terms); OP Stack is MIT.
- **Sovereign PoS chain (Cosmos SDK / Avalanche L1) with a token** — deferred: needs an independent validator set and a
  token from day one to be secure.
- **Keep Besu and add outside validators** — continues in parallel as the record chain; does not give Ethereum-backed security.

## Consequences
- Ongoing Base fees for batches and output roots (measured on testnet before mainnet).
- New operational surface: sequencer, batcher, proposer, challenger keys (KMS/keystore, never in repo).
- Honest Stage 0 description in every public surface (ADR marketing-copy rules apply).
