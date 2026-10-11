# Security Review — UnyKorn Chain contracts (free, self-serve)

- **Date:** 2026-10-11
- **Branch:** `security/free-review-2026-10` (repo `dev/blockchain/unykorn-chain`)
- **Reviewer:** Claude (AI agent), for Kevan / UnyKorn LLC. This is an internal self-review, **not** an independent audit. Do not describe it publicly as an audit.
- **Deploys:** none. Nothing in this review was deployed to any chain. The registry live on UnyKorn Chain (`0x81d1a818140b91B59542F822C9cD9b3eBD4dCF46`, chainId 37332, source: memory note `project_unykorn_chain_besu_2026_10_10`) still runs the **pre-review** code.

```
FORGE-CLASS: entity=UnyKorn LLC  sec=MED  claims=NONE  custody=NONE
             hearth=NONE  chain=READ (review only; any redeploy = ISSUE, separate go)
             surface=INTERNAL
```

## 1. Scope

### In scope (deep review)

| Contract | Path | nSLOC (Aderyn) | State |
|---|---|---|---|
| AnchorRegistry | `contracts/src/AnchorRegistry.sol` | 65 before, 57 after | REAL, live on UnyKorn Chain (pre-review build) |

### Asked for, not present in any repo

| Item | Finding |
|---|---|
| ERC-8004 registries (Identity / Reputation / Validation) | **ABSENT.** No Solidity mentioning 8004, `ReputationRegistry` or `ValidationRegistry` under `dev/blockchain/*`, `dev/smart-contract-builder` or anywhere under `C:\Users\Kevan` to depth 7 (searched 2026-10-11). |
| ERC-3643 asset token | **No reference T-REX code in-repo.** Two custom "ERC-3643-style" tokens exist (below). Neither is the T-REX reference, so neither is recommended for deployment. |

### Inventory only (not deep-reviewed)

`dev/blockchain/ld-capital-contracts` **does not exist on disk** (checked 2026-10-11). The folders named in older notes live directly in `dev/blockchain/`.

| Repo / folder | .sol files (excl. tests/libs) | OpenZeppelin | Notes |
|---|---|---|---|
| `dev/smart-contract-builder` | ~80 (approx. 6.5K non-comment lines) | imports `@openzeppelin/contracts` **5.0.2** from `lib/` — `lib/openzeppelin-contracts` is **not git-tracked**, so the dependency is not pinned in the repo | Includes `rwa/permissioned-security/{PermissionedToken,IdentityRegistry,ClaimTopicsRegistry}.sol`: custom ERC-20 + identity gating. It does not implement the ERC-3643 `IToken` surface (no `setOnchainID`, `recoveryAddress`, batch ops, ModularCompliance). Treat as SKELETON for ERC-3643 purposes. |
| `dev/blockchain/GA-RWA-EDGE/contracts` | 27 (approx. 2.2K lines) | **none.** Hand-rolled `core/ReentrancyGuard.sol`, `core/ECDSALib.sol` and `interfaces/IERC20.sol` (Apache-2.0, pragma 0.8.36) | `compliance/LDSecurityToken.sol` calls itself "ERC-3643-style" and names **LD Capital** — a separate entity, so not a UnyKorn deploy. Re-implemented crypto/reentrancy primitives should be replaced with pinned OZ imports before any use. |
| `dev/blockchain/donkai-core/contracts` | 6 | not checked | Out of scope |
| `dev/blockchain/Relics/contracts` | 2 | not checked | Out of scope |
| `dev/blockchain/unykorn-monad-os/contracts` | 8 | no OZ imports found | Out of scope; includes `TroptionsGateway.sol` (retired brand) |
| `dev/blockchain/unykorn-substrate/polkadot-sdk/**` | upstream fixtures | vendored upstream | Not UnyKorn code |

## 2. Tools and versions

| Tool | Version | How it ran | Raw output |
|---|---|---|---|
| Foundry `forge` | 1.6.0-nightly (`5e88010a`) | `forge test`, `forge coverage` | `reports/{before,after}/forge-*.txt` |
| solc | 0.8.24, EVM `shanghai`, optimizer 200 | via Foundry | — |
| forge-std | 1.16.2 (vendored in `lib/`) | tests | — |
| Slither | 0.11.6 | isolated venv (Python 3.11), `python -I -m slither . --filter-paths "lib\|test\|node_modules"` | `reports/{before,after}/slither.{txt,json}` |
| Aderyn | 0.6.8 (official linux x86_64 release, sha256 checked, run in WSL Ubuntu 24.04) | `aderyn . --src src` | `reports/{before,after}/aderyn.md` |
| solhint | 6.2.5 | `solhint:recommended` (before); `contracts/.solhint.json` (after) | `reports/{before,after}/solhint.txt` |
| OpenZeppelin Contracts | 5.7.0 (npm, exact pin, `package-lock.json` integrity `sha512-IL2AZpI+…9ILA==`) | `npm ci` in `contracts/` | — |

Aderyn could not be built on Windows (`cargo install` failed: paging file too small) and has no Windows npm binary, so it ran in WSL.

## 3. Results summary (counts by severity)

| Source | Before | After |
|---|---|---|
| Slither (102 detectors) | 0 | 0 |
| Aderyn (88 detectors) | High 0 · Low 1 (Centralization Risk, 2 instances) | High 0 · Low 1 (Centralization Risk, 3 instances) — acknowledged, by design |
| solhint | 0 errors · 34 warnings (NatSpec, gas-indexed-events, constructor visibility) | 0 errors · 0 warnings (2 rules configured, see AR-09) |
| Manual review | Low 2 · Info 6 | Low 1 open (AR-03, operational) · Info 6 acknowledged/documented |

Totals check: before = 2 Low (AR-01, AR-03) + 6 Info (AR-04..AR-09) = 8. After = 9 rows, because the fix adds AR-02 (Info, guarded): AR-01 and AR-09 fixed, AR-02 guarded, AR-03 open, AR-04..AR-08 (5) acknowledged. 2 + 1 + 1 + 5 = 9.

## 4. Findings

| ID | Severity | Title | Source | Verdict | Status |
|---|---|---|---|---|---|
| AR-01 | Low | Single-step `transferOwnership`: a mistyped address permanently loses writer management | Manual | Real | **FIXED** `324d13b` (OZ `Ownable2Step`) |
| AR-02 | Info | Inherited `renounceOwnership` would freeze the writer set (a leaked writer key could never be revoked) | Manual (introduced by AR-01 fix) | Real for the new code | **GUARDED** `324d13b` (reverts `RenounceDisabled`) |
| AR-03 | Low | Owner and writer are the same key, held on the Oracle prod host (`/etc/unykorn-chain/anchor/keystore.json` per memory note) | Manual + Aderyn L-1 | Real, operational | **OPEN** — needs Kevan |
| AR-04 | Info | Any writer can append to any stream (no per-stream ACL) | Manual + Aderyn L-1 | By design (one writer today) | Acknowledged |
| AR-05 | Info | `getAnchor` returns an all-zero struct for seq 0 or beyond `seqOf` instead of reverting | Manual | By design | Documented in NatSpec; test `test_unknownSeqReturnsEmptyAnchor` |
| AR-06 | Info | `firstRef/lastRef` are not checked against the previous anchor (gaps and overlaps allowed) | Manual | By design (rail receipt ids are unordered; some receipts were anchored twice, per memory note) | Acknowledged; verifiers must not infer completeness from refs |
| AR-07 | Info | The contract proves order and append-only history, not truth: a writer can anchor any root, and the 4 QBFT validators (one operator, one host) could censor or rewrite recent blocks | Manual | Trust assumption | Mitigated in part by the daily Base checkpoint (memory note); residual risk |
| AR-08 | Info | `SPDX-License-Identifier: UNLICENSED` | Manual | Real | Decide license before publishing source or verifying on an explorer |
| AR-09 | Info | 34 solhint warnings (missing NatSpec etc.) | solhint | 32 real (docs), 2 false positive / not adopted | **FIXED** `324d13b`: full NatSpec; `func-visibility` set to ignore constructors (false positive on ≥0.7); `gas-indexed-events` off (count/refs are not query keys) |
| Aderyn L-1 | Low | Centralization Risk (`setWriter`, `renounceOwnership`, `Ownable`) | Aderyn | True but intended: this is an operator registry | Acknowledged; see AR-03/AR-04 |

### AR-01 detail
Before: `transferOwnership(newOwner)` set `owner = newOwner` at once. A wrong but non-zero address would leave nobody able to add or revoke writers. After: `AnchorRegistry is Ownable2Step`; the new owner must call `acceptOwnership()`. Exercised (not read) by `test_ownershipTransferIsTwoStep`: owner unchanged after transfer, stranger's `acceptOwnership` reverts `OwnableUnauthorizedAccount`, old owner loses `setWriter` after acceptance.

### AR-03 detail (recommended, not done)
A compromise of the Oracle host gives the attacker both writer and owner. They still cannot rewrite or delete history (hash chain + `BadPrev`), but they can add rogue writers and remove ours. With the new two-step flow: create an owner key that never touches a server (hardware wallet), `transferOwnership(cold)`, `acceptOwnership()` from the cold key, keep the server key as writer only. This needs a redeploy first (the live registry is pre-review code) — a `chain=ISSUE` action needing Kevan's go.

### ABI changes in the fixed build (for whoever redeploys)
- Removed: `event OwnerChanged`, `error NotOwner`. Added: `event OwnershipTransferred`, `event OwnershipTransferStarted`, `error OwnableUnauthorizedAccount(address)`, `error OwnableInvalidOwner(address)`, `error RenounceDisabled()`, `pendingOwner()`, `acceptOwnership()`.
- Unchanged: `anchor`, `latestRoot`, `seqOf`, `getAnchor`, `isWriter`, `setWriter`, `owner`, `WriterSet`, `Anchored`. The anchor service (`anchor/core.mjs`, `anchor/checkpoint-base.mjs`) uses only `anchor`, `latestRoot`, `seqOf`, so it needs no code change.
- `transferOwnership(address(0))` no longer reverts `ZeroAddress`; under OZ it cancels a pending transfer (owner unchanged).
- A redeploy starts new, empty hash chains. Whoever redeploys must either keep the old registry readable as history or re-anchor from the old latest roots. This is a founder decision.

## 5. Tests and coverage

| | Before | After |
|---|---|---|
| Tests | 7 unit | 14 (13 unit + 1 fuzz; fuzz run at 5,000 runs for the report) |
| Result | 7/7 pass | 14/14 pass |
| `src/AnchorRegistry.sol` lines | 87.50% (28/32) | **100.00% (26/26)** |
| statements | 86.11% (31/36) | **100.00% (29/29)** |
| branches | 75.00% (6/8) | **100.00% (6/6)** |
| functions | 85.71% (6/7) | **100.00% (6/6)** |

New property test `testFuzz_chainStaysLinked`: for 1–40 anchors, every stored anchor's `prevRoot` equals the previous root, the first is 0, and any `prevRoot` other than the latest root reverts `BadPrev`.

TDD record: `reports/tdd/red-ownership.txt` (compile failure: `pendingOwner` not found) at `d764178`, `reports/tdd/green-ownership.txt` at `324d13b`.

Reproduce:
```
cd contracts
npm ci
forge test
FOUNDRY_FUZZ_RUNS=5000 forge test
forge coverage --report summary --no-match-coverage "node_modules|test"
```

## 6. Residual risks

1. Pre-review code is what is live (`0x81d1…CF46`). AR-01 is not fixed on chain until a redeploy.
2. AR-03 (one hot key is both owner and writer) stays open until ownership moves to a cold key.
3. Chain-level trust (AR-07): one operator runs all 4 validators on one host. The contract cannot defend against that; the daily Base checkpoint is the external anchor.
4. Foundry is a nightly build. Use a stable Foundry release for an external audit so results reproduce.
5. Static tools found nothing material, but they cannot see business-logic intent. The manual review is by an AI agent, not an independent auditor.

## 7. Reference implementations to adopt unchanged (ERC-8004, ERC-3643)

| Component | Recommended source | Version / commit | License | Published audit | Notes |
|---|---|---|---|---|---|
| OpenZeppelin Contracts | github.com/OpenZeppelin/openzeppelin-contracts | **v5.7.0** (released 2026-07-29) | MIT | Latest listed audit: Feb 2026, v5.6.0 (`audits/2026-02-v5.6.pdf`). **No v5.7 audit listed** in `audits/README.md` as of 2026-10-11. `access/Ownable.sol`, `access/Ownable2Step.sol` and `utils/Context.sol` are **unchanged** between v5.6.1 and v5.7.0 (checked with the GitHub compare API). | Used by AnchorRegistry |
| ERC-8004 registries | github.com/erc-8004/erc-8004-contracts | `main` @ `b9e466c25074` (2026-08-15); package version 1.0.0; no release tags | Files say `SPDX: MIT`, but the repo has **no LICENSE file** (GitHub reports none) | **None found** (README and repo searched 2026-10-11) | UUPS-upgradeable; uses `@openzeppelin/contracts(-upgradeable) ^5.4.0`. Approx. nSLOC: Identity 167 + Reputation 303 + Validation 155 ≈ 625 (rough count, not Aderyn). Canonical deployments listed in the README for Ethereum, Base, Arbitrum, Avalanche, Abstract (e.g. IdentityRegistry `0x8004A169FB4a3325136EB29fA0ceB6D2e539a432` on Base mainnet; ReputationRegistry `0x8004BAa1…9b63`). No ValidationRegistry address is listed. |
| ERC-3643 (T-REX) | github.com/ERC-3643/ERC-3643 (the old `TokenySolutions/T-REX` repo is **archived**) | **4.1.3** (latest non-pre-release, 2025-06-12); `main` @ `2f0704dee965` | GPL-3.0 | Hacken audit of T-REX v4, linked from the README: https://tokeny.com/wp-content/uploads/2023/04/Tokeny_TREX-v4_SC_Audit_Report.pdf (link returns HTTP 200; **which exact commit and version it covers is UNVERIFIED** — read the PDF before relying on it) | Depends on `@onchain-id/solidity ^2.0.0` and OZ **4.x** (`^4.8.3`). GPL-3.0 has copyleft consequences for any code that links to it, so counsel should confirm. ONCHAINID (github.com/onchain-id/solidity): latest stable 2.2.1; audit **UNVERIFIED**. |

## 8. Audit-ready checklist (for a small paid or competitive audit later)

- [x] Single, pinned compiler (`0.8.24`), pinned EVM version, optimizer settings in `foundry.toml`
- [x] Dependencies pinned exactly with a lockfile (`@openzeppelin/contracts` 5.7.0); no copied or modified OZ code in `src/`
- [x] 100% line/branch/function coverage on in-scope code, plus a fuzz property for the core invariant
- [x] Slither, Aderyn, solhint clean or triaged, raw reports committed under `reports/`
- [x] Full NatSpec; known trust assumptions written down (§4, §6)
- [ ] Switch to a **stable** Foundry release and record its version
- [ ] Decide the license (AR-08)
- [ ] Freeze a commit hash for the audit; write a short threat model (actors: owner, writer, validators, readers)
- [ ] Decide ERC-8004 deployment model (see below) and ERC-3643 path (T-REX 4.1.3 unchanged + counsel on GPL and securities)
- [ ] Deployment script plus config review (owner = cold key, writer = server key) in scope

**What an auditor would actually need to read**

| Item | nSLOC | Audited upstream? |
|---|---|---|
| AnchorRegistry (ours) | 57 | No — the only custom code today |
| OZ `Ownable` + `Ownable2Step` + `Context` (inherited) | small | Yes — OZ audits (code identical to audited 5.6.x) |
| ERC-8004 reference registries, *if we deploy our own copy* | ≈625 (approx.) | **No published audit found**; also upgradeable (proxy/upgrade-auth review) |
| T-REX 4.1.3 + ONCHAINID, *if adopted unchanged* | not counted | T-REX v4: Hacken (version coverage UNVERIFIED); ONCHAINID: UNVERIFIED |
| Our glue: deploy scripts, T-REX factory config, compliance-module choices | TBD | No |

## 9. Cheapest path to an external review (recommendation)

1. **Do not pay to audit 57 nSLOC alone.** AnchorRegistry is small, has no funds, and its worst case is bounded (no history rewrite). Fix AR-03 when redeploying and keep it in the bundle below.
2. **Do not deploy our own ERC-8004 registries unless we need them on UnyKorn Chain.** Using the canonical deployments that already exist on other chains adds **zero** audit scope. If we do need them here, they become the biggest audit item (≈625 nSLOC, upgradeable, no published audit). Also ask the maintainers for audit status and a LICENSE file first.
3. **ERC-3643: adopt T-REX 4.1.3 unchanged** (no forks, no edits), and use only its built-in compliance modules. Then the audit scope is just our deployment and configuration. Do not deploy `PermissionedToken` (smart-contract-builder) or `LDSecurityToken` (GA-RWA-EDGE, LD Capital entity). Counsel must clear GPL-3.0 and securities questions before anything is issued (`chain=ISSUE`).
4. **One bundled private review** when the ERC-3643 path is decided: AnchorRegistry + deploy scripts + T-REX config (+ ERC-8004 only if self-deployed). A solo or small-firm reviewer priced by nSLOC is likely the cheapest option. Competitive audit contests usually need a minimum prize pool that would not pay off at this size (typical minimums UNVERIFIED; get quotes).
5. Until then, run the free tools again on every change (`reports/` commands above). Add Slither, Aderyn (Linux runner) and `forge test` to CI.
