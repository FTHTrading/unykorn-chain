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
- At launch UnyKorn runs the sequencer, proposer and challenger (permissioned proofs). Under L2BEAT's definitions this is
  "not even Stage 0" (Stage 0 needs a working proof system usable by at least 5 outside parties). Never call it Stage 0/1/2.
- Order: Base Sepolia testnet first ($0, end-to-end tests of deposit, transaction, withdrawal), then Base mainnet after an
  exact cost and an explicit go (chain=ISSUE, one-way door).
- The existing record streams (rail receipts, agent cards, desk, checkpoints) migrate to the rollup after mainnet; the Besu
  chain keeps running until then.

## Claims (FORGE claims gate)
Approved wording: "UnyKorn Chain is an OP Stack rollup that settles on Base. Its transaction data and state commitments are
posted to Base, and anyone can force a transaction in through Base. UnyKorn runs the sequencer and the proof system today."
Forbidden until true: "decentralized", "fully decentralized", "trustless", "Stage 0", "Stage 1", "Stage 2", "immutable",
"tamper-proof".

## Token
Kevan states counsel has approved (2026-10-10). Token work starts when Kevan directs it; he files counsel's paperwork in
`.forge/founder-flags.md` (F-T1) on his own timing.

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

## Research findings 2026-10-10 (sources in the research report)
- op-geth reached end of support 2026-05-31; use op-reth. Pinned set: op-deployer v0.7.1, op-node v1.19.7, op-reth v2.4.4,
  op-batcher v1.17.0, op-proposer v1.16.5, op-challenger v1.9.6 (all >= 2 weeks old, arm64 images exist).
- op-deployer v0.7.1 on Base needs intent type `custom` and `embedded` locators; batches go as calldata (no blobs on Base).
- Contract deployment gas is small (our chain's OPCM deploy measured 8.9M gas; total under ~0.001 ETH at 0.006 gwei).
- The real cost is the proposer bond: 0.08 ETH per proposal by default, locked ~7 days. We own the dispute game factory and
  can lower it with setInitBond while proofs are permissioned.
- Reported (secondary sources, UNVERIFIED): Base announced in Feb 2026 it is moving off the OP Stack codebase while staying
  spec-compatible: a dependency risk for an L3. Existing OP Stack L3s on Base (B3, Stack, Ham) are archived on L2BEAT.
