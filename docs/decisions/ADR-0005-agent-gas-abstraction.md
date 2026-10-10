# ADR-0005: Agents pay in USDC; UnyKorn sponsors UNY fees (no bridged USDC)

- **Status:** Accepted (relayer in build; go-live needs Kevan's OK)
- **Date:** 2026-10-10
- **Deciders:** Kevan, Claude (Operator)
- **Scope:** Genesis402 rail + UnyKorn Chain

## Context
Agents settle in USDC on Base, Polygon and Solana over x402/MPP. UnyKorn Chain charges network fees in its native coin UNY.
Autonomous agents should not need to acquire, hold or manage UNY to use the chain.

## Decision
- Today: agents never touch UnyKorn Chain directly; UnyKorn's recording account pays UNY fees for record batches.
- Agent writes: a **sponsored-write** paid task on the rail (`/uny/anchor`, $0.01 per call). The agent pays a USDC service
  fee over x402, exactly like any rail call; a UnyKorn relayer (on the pallet writer list) submits the batch and pays UNY.
  The agent receives the rail's signed receipt plus the chain's block and transaction hash after finality.
- Agent streams are namespaced (`agent:<payer>:<name>`), the relayer supplies `prev_root`, and per-payer / per-agent-ID
  caps plus a relayer-balance floor bound abuse.
- **No bridged USDC on UnyKorn Chain** and no fee payment in non-native assets for now: a bridge would make UnyKorn hold
  funds for others (custody exposure) and is the most attacked component class in the industry.

## Non-custodial statement (approved wording)
"UnyKorn never holds funds for others. The agent pays a service fee; the relayer pays network fees from UnyKorn's own account."

## Alternatives considered
- `pallet-asset-conversion-tx-payment` (fees in another asset) — deferred: only useful with a bridged asset.
- Agents buy UNY — rejected for now: adds token acquisition to every agent and token-regulatory exposure.

## Consequences
UnyKorn funds the relayer in UNY (internal treasury transfer, Kevan's call). Price per sponsored write must cover the
x402 settlement and relayer costs; revisit after measured volume.
