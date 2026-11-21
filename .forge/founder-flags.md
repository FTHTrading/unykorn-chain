# Founder Flags — Kevan sign-off required

## OPEN FLAGS

### F-T1 (token issuance) — Kevan's call, on his timing
Kevan states counsel has approved (2026-10-10). He adds counsel's paperwork to this file when he is ready; do not ask him
for it. No token is deployed, minted, sold or announced by the Operator on its own initiative; token work starts when
Kevan directs it.

### F-R1 (BLOCKS: Base mainnet rollup deployment) — Mainnet go with exact cost
**Question:** after the Base Sepolia test passes, Kevan approves the mainnet deployment with the measured ETH cost for
contracts and the monthly batch/proposal cost.

### F-P1 (BLOCKS: any change to `uny-validator@2..4` on unykorn-rail-01; ADR-0007) — Which UNY nodes stay archive
**Question:** (1) Does `uny-validator@1` stay the one archive validator? (2) Does `uny-rpc` stay archive? (3) Do we prune
`v2..v4` at all, now, or only after the WAL restart (brief Section 0)?

**Why it matters:** a pruned node cannot go back to archive without a full resync; a deleted archive db has no copy. The
disk holds ≈ 12 h to the 2 GB stop line at today's 7.6–7.9 GB/day (measured 17:59Z 2026-11-01), and pruning alone does not
change that rate (about 98% of growth is UNY, most of it undeleted RocksDB write-ahead logs, 5.53 GB now).

**Options:** (a) v1 and rpc archive, prune v2..v4 as briefed; (b) rolling restart of the UNY nodes first (releases ≈ 5.5 GB,
derived), then decide on pruning; (c) no pruning, grow the boot volume when Oracle resets the MFA.

**Recommendation:** v1 stays archive (every UNY node bootstraps from it on 127.0.0.1:30433) and rpc stays archive (public
read node, boot/reserved peer of the four AWS nodes, full-sync source). Take (b) before any prune; do (a) afterwards only if
the freed 0.8–2.9 GB (UNVERIFIED estimate) is still wanted.

**Gate:** no change to the three units, no deletion of any `db` directory, and no restart of any UNY node until Kevan answers
here or in chat, and then per node ("go node N"). Brief: `war-room/orchestrator/dispatch/BRIEF-rail-uny-prune-2026-11-01.md`.

## RESOLVED FLAGS
_(none yet)_
