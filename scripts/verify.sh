#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "[1/3] Verifying anchor library tests..."
(cd anchor && npm ci --no-audit --no-fund && node --test lib.test.mjs)

echo "[2/3] Verifying Foundry smart contracts..."
(cd contracts && npm ci --no-audit --no-fund && forge build && forge test)

echo "[3/3] Scanning tracked files for secret patterns..."
if git grep -n -E "(sk_live_|pk_live_|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----)" -- ':!scripts/*'; then
  echo "ERROR: Potential secret detected."
  exit 1
fi

echo "PASS: unykorn-chain verification complete."
