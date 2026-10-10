# ADR-0004: Validator decentralization path for UnyKorn Chain

- **Status:** Accepted (steps A–B in build; C–E later)
- **Date:** 2026-10-10
- **Deciders:** Kevan, Claude (Operator)
- **Scope:** UnyKorn Chain (Rust, Polkadot SDK)

## Context
UnyKorn Chain Beta runs 4 validators, all operated by UnyKorn on one Oracle host (genesis 0x62592c99…1997d). GRANDPA
tolerates one faulty validator out of four, but one host and one operator can halt or censor the chain. The daily Base
checkpoint (record chain) and the rail's Ed25519-signed receipts make rewriting detectable; they do not prevent censorship.

## Decision
Decentralize in five steps, each a tracked milestone:

| Step | Change | Gate |
|---|---|---|
| A | One validator per machine across at least two providers (second Oracle VM, AWS); new production session keys | Kevan: Oracle sign-in, AWS spend |
| B | Runtime v101: `pallet-session` + custom `pallet-validator-set` (SessionManager) + Council (`pallet-collective` + `pallet-membership`); add/remove validators by Root or ≥2/3 Council; minimum 3 validators; in-place migration from fixed Aura/GRANDPA authorities | Rehearsed upgrade on a local 4-validator network before the live chain |
| C | Independent operators (partners, counsel, auditor) run validators under a written operator agreement | Recruiting |
| D | Remove `sudo`; upgrades and validator changes only through on-chain governance | After B and C |
| E | Staking-based elections with UNY | Only when Kevan directs token economics |

## Targets before using "censorship-resistant"
At least 7 validators; at least 3 independent organizations; no operator above one third of validators; at least 2
cloud providers.

## Claims
Approved now: "UnyKorn runs the validators today; moving to independently operated validators is the next milestone."
Forbidden until the targets are met: "decentralized", "censorship-resistant", "permissionless", "trustless".

## Consequences
Runtime upgrades become routine operations (rehearsed, with rollback by a follow-up setCode while sudo exists). Session
keys must be rotated per validator via `author_rotateKeys` on each node and `session.setKeys`.
