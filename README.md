# UnyKorn Chain

UnyKorn Chain anchoring contracts, Merkle batch anchor workers, and operational runbooks for FTHTrading / UnyKorn LLC.

## Architecture

- `contracts/` — Foundry project (`AnchorRegistry.sol` on Solidity 0.8.24 with OpenZeppelin `Ownable2Step` and per-stream hash-chained Merkle roots).
- `anchor/` — Node.js ESM anchor workers (`core.mjs`, `lib.mjs`, `anchor-all.mjs`, `checkpoint-base.mjs`) that canonicalize records, compute SHA-256 Merkle roots, verify hash chains, and submit anchor batches.
- `docs/decisions/` — Architecture Decision Records (`ADR-0001` through `ADR-0006`).
- `ops/` — Systemd unit files and operational runbooks.

## Quickstart

### Prerequisites

- Node.js 20+
- Foundry (`forge`, `cast`)

### Contracts

```bash
cd contracts
npm ci
forge build
forge test -vvv
```

### Anchor Workers

```bash
cd anchor
npm ci
node --test lib.test.mjs
```

### One-Click Verification

```bash
# Linux / macOS
./scripts/verify.sh

# Windows PowerShell
./scripts/verify.ps1
```
