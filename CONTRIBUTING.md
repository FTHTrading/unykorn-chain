# Contributing to UnyKorn Chain

Thank you for contributing to UnyKorn Chain. All contributions are governed by the
[MIT License](LICENSE) and our [Code of Conduct](CODE_OF_CONDUCT.md).

## Architectural Invariants

1. **Non-Custodial Infrastructure ("Rails, Not Vaults"):**
   unykorn-chain is strictly non-custodial record-anchoring infrastructure.
   Do not introduce key custody, omnibus fund-holding, pooled balances, or
   broker-dealer execution logic.
2. **Integer-Only Financial Math:**
   All token, gas, fee, and settlement arithmetic in Solidity (uint256) and
   Node.js (igint) must use integer-only math with explicit rounding and zero
   floating-point arithmetic.
3. **Secret Hygiene & Zero-Emoji Standard:**
   Never commit private keys, seeds, .env files, API tokens, or workstation
   paths (see [SECURITY.md](SECURITY.md)). Keep documentation and commit
   messages strictly free of emojis.

## Pull Request Workflow

1. Fork or branch from main using a descriptive branch name (eat/...,
   ix/..., chore/...). Never push directly to main.
2. Sign all commits with an SSH signing key:
   `ash
   git commit -S -m "type: concise summary"
   `
3. Run the full verification suite before opening a pull request:
   `ash
   cd contracts && npm ci && forge build && forge test -vvv
   cd ../anchor && npm ci && node --test lib.test.mjs
   `
4. Open a pull request against main, complete the PR checklist, and wait for
   all CI checks (Contracts (Foundry), Anchor Workers (Node), and
   Secret Pattern Scan) to pass.