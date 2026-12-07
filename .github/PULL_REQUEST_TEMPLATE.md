## Summary
Describe what this pull request changes and why.

## Checklist
- [ ] Changes are on a feature branch (never committed directly to main)
- [ ] All commits are SSH-signed (git commit -S)
- [ ] Non-custodial architecture ("Rails, Not Vaults") preserved — no custody or pooled fund-holding logic
- [ ] Integer-only financial math preserved (uint256 / u128 / i128 / igint, zero floats in financial paths)
- [ ] Local verification and tests pass with zero warnings or regressions
- [ ] Zero secrets, keys, .env files, or workstation paths committed ([SECURITY.md](SECURITY.md))
- [ ] Documentation updated where applicable (zero emojis)