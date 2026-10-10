# ADR-0003: UnyKorn Chain in Rust on the Polkadot SDK (Substrate)

- **Status:** Accepted (build)
- **Date:** 2026-10-10
- **Deciders:** Kevan, Claude (Operator)
- **Scope:** Cross-cutting
- **Supersedes:** ADR-0002 for the "own chain" goal (the OP Stack rollup on Base is not pursued now)

## Context
After the OP Stack research (permissioned L3s on Base rate "not even Stage 0", existing ones archived, Base reportedly
leaving the OP Stack codebase, 0.08 ETH proposer bonds), Kevan directed: "then build our own chain on rust."

On disk there are 17 Rust "L1" workspaces (Genesis, UnyKorn-L-1, Apostle, Donkai, Novachain, …). Each hand-rolls consensus,
most have few or no tests, and Apostle failed its audit on 2026-10-10 (in-memory blocks, open mint). `Legal-Chain-Rust-`
on GitHub is Substrate but pinned to polkadot-stable2409 (two years of fixes behind).

## Decision
Build UnyKorn Chain on the **Polkadot SDK (Substrate), Rust**, from Parity's solochain template at
**polkadot-stable2606-2** (released 2026-09-15):
- Block production Aura, finality GRANDPA (deterministic finality), 4 validators at launch on our Oracle host.
- Custom `pallet-anchor` (Rust) carries the record streams with the same rules as the Solidity AnchorRegistry
  (writer list managed by Root; one hash chain per stream; empty/bad-range/bad-prev batches refused).
- Native balances for fees; token name, supply and distribution are Kevan's to set. No sale or public token claim by the
  Operator; token work proceeds when Kevan directs it.
- Polkadot.js Apps works as an explorer against our public RPC from day one.

## Path to decentralization (tracked milestones, not launch claims)
1. Validators spread across machines and providers; production session keys.
2. Replace the fixed Aura authority set with `pallet-session` + staking (NPoS) or a validator-set pallet governed on chain,
   so outside operators can join and be removed by rule, not by us.
3. Remove `sudo`; move upgrades to on-chain governance.
4. Independent operators hold a majority of validators. Only then use the word "decentralized".

## Claims
Approved at launch: "UnyKorn Chain is a Rust blockchain built on the Polkadot SDK, the framework behind Polkadot. It has
deterministic finality (GRANDPA). UnyKorn runs the validators today; opening the validator set is the next milestone."
Forbidden until true: "decentralized", "permissionless", "trustless", "immutable", "tamper-proof", "first".

## Alternatives considered
- **Revive one of the 17 custom Rust chains** — rejected: unproven consensus, little or no test coverage (ANVIL I-8).
- **Upgrade `Legal-Chain-Rust-`** — rejected as a base (old SDK, different brand); its pallets can be ported later.
- **OP Stack rollup on Base** — see ADR-0002 findings; not pursued now.
- **Cosmos SDK** — Go, not Rust.

## Consequences
- Native arm64 build for the Oracle host (built in Docker; no host toolchain).
- The Besu record chain and its Base checkpoint keep running until the Rust chain carries the streams.
- New operational surface: node keys, session keys, sudo key (keystores, never in repo).
