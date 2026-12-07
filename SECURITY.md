# Security Policy

## Reporting a Vulnerability

Please report security vulnerabilities privately to the `FTHTrading` organization security team at `security@unykorn.org` or through GitHub private vulnerability reporting. Do not open a public issue or post exploit details publicly.

Include in your report:
- A clear description of the vulnerability and affected files or contracts.
- Steps to reproduce or a minimal proof of concept.
- Potential security impact.

Do not include production keys, wallet seeds, or sensitive credentials in any report.

## Response Process

1. Reports are acknowledged within 48 hours.
2. Confirmed findings are reproduced with a regression test prior to remediation.
3. Fixes are reviewed and validated in CI before release.

## Scope

- `contracts/` — Foundry smart contracts (`AnchorRegistry.sol`).
- `anchor/` — Node.js Merkle batch anchoring workers.
- `ops/` — Operational configurations.
