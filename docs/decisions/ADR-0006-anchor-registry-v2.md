# ADR-0006: AnchorRegistry v2 (Ownable2Step), v1 kept as read-only history

- **Status:** Accepted and deployed 2026-10-11 ~05:48Z on Kevan's direct go in the Operator session ("go uny and contract"). v2 = `0xbd755333f1b6159bf48a930b61589ca5bc45318f` (deployer/owner/writer 0x6a77…6fbd). Seeds: desk tx 0x321a8bb3…5f57 (block 37851), rail tx 0x17b2400d…5dbd (37853), agents tx 0x5e87bdec…b1e0 (37855); all checks true (v2 seq 1, roots equal v1, v1 unchanged, owner/writer = deployer). Service drop-ins: ANCHOR_REGISTRY + ANCHOR_SEQ_BASE {desk:13, rail:10, agents:1} on unykorn-anchor and unykorn-checkpoint. First post-cutover cycle ran clean (nothing new); first v2 batch posts at the next desk activity. Explorer deployed (shows v1 until the first v2 batch). Full deploy output: ADR-0006-deploy-output-2026-10-11.json. Open: AR-03, move ownership to a hardware wallet (Kevan).
- **Date:** 2026-10-11
- **Deciders:** Kevan, Claude
- **Scope:** EVM record chain (Besu QBFT, chainId 37332)

```
FORGE-CLASS: entity=UnyKorn LLC  sec=HIGH  claims=NONE  custody=NONE
             hearth=NONE  chain=ISSUE (contract deploy, no value)  surface=PUBLIC (proof.unykorn.org shows the address)
```

## Context
The live registry `0x81d1a818140b91B59542F822C9cD9b3eBD4dCF46` (v1) runs the pre-review build. It has single-step ownership (AR-01 in `contracts/SECURITY-REVIEW.md`). The fixed build (`324d13b`, OZ 5.7.0 `Ownable2Step`, renounce disabled) needs a new deployment. A contract cannot be upgraded in place. A new registry starts each stream at on-chain seq 1, but the desk and the public ledger key anchors by `(stream, seq)` (`unykorn-desk/migrations/0003_anchors.sql`). If v2 batches were posted with their raw seq, they would collide with v1 rows. The desk insert would then fail after the chain transaction succeeded, and the same records would be anchored again every 15 minutes.

## Decision
1. v1 is never destroyed or written again. It stays readable as history.
2. v2 is deployed from the same owner/writer key as v1 (`0x6a7781202E2d2989748C4edf72AE6AD2064F6fbd`, Oracle keystore `/etc/unykorn-chain/anchor/keystore.json`), with `anchor/deploy-registry-v2.mjs`.
3. **Seed:** each stream's v2 seq 1 restates v1's latest anchor: same `root`, `count`, `firstRef`, `lastRef`, with `prevRoot = 0`. The seed is not posted to the desk because it adds no records.
4. **Numbering:** the desk keeps one continuous seq per stream. With `N` = the v1 latest seq of the stream:
   - desk seq = N + on-chain seq − 1
   - on-chain seq (in v2) = desk seq − N + 1
   The first real v2 batch (on-chain seq 2) has `prevRoot` = v1's latest root and desk seq N + 1. So the root chain on the desk continues with no break. Desk rows record `contract` = v2 for every batch after the cutover, so a verifier knows which contract and which mapping to use.
5. Configuration lives in the environment, not in code (`anchor/core.mjs`): `ANCHOR_REGISTRY` = v2 address, `ANCHOR_SEQ_BASE` = `{"desk":N,"rail":N,"agents":N}`. The service refuses to start if the registry is not v1 and the base is incomplete. The daily Base checkpoint summary reads the same config and reports desk-numbered seqs, plus the registry address.
6. proof.unykorn.org shows the registry of the newest EVM batch, and lists v1 under `previous_registries` (`unykorn-chain-explorer/src/queries.js` `registryOf`).

v1 heads read on 2026-10-11 at block 37025 (the deploy script re-reads them during the cutover with the timer stopped. The values it prints are authoritative.)

| Stream | v1 latest seq (N) | v1 latest root |
|---|---|---|
| desk | 13 | `0xed8da98620cfc63b12e1cd8b27eb6b600e6d04a8247859fb9ce42fea78dd1836` |
| rail | 10 | `0x6642b43e64d2710523d73bfce41e609e715cecd2c238af69ce11726d0d3cf39c` |
| agents | 1 | `0x9ae8553f8e0c5e5382388a22834d8dbaeef1647edd04c3eb87b0062e563f9e5c` |

## Alternatives considered
- **Raw v2 seq on the desk:** rejected, because it collides with the `(stream, seq)` primary key (see Context).
- **New stream names (e.g. `desk2`):** rejected. It splits one history into two on every page, and changes the desk allow-list and the public labels.
- **Re-anchor all v1 batches into v2:** rejected. It writes 24 duplicate anchors with new timestamps, and the old blocks/transactions would no longer match the desk rows.

## Consequences
- AR-01 is fixed on chain. AR-03 stays open until Kevan moves v2 ownership to a hardware wallet (`transferOwnership(cold)`, then `acceptOwnership()` from the cold key). The server key stays writer-only.
- Anyone verifying an old batch reads v1 by its desk seq. For a batch after the cutover, they read v2 at desk seq − N + 1.

## Rehearsal (local anvil, 2026-10-11)
v1 with desk 3 / rail 2 / agents 1 anchors. `deploy-registry-v2.mjs --dry-run` read the plan. The real run deployed v2, seeded 3 streams, and every check passed: v2 seq 1, v2 root = v1 root, v1 unchanged, owner and writer = deployer. Then a desk anchor with `prevRoot = 0` reverted `BadPrev`, and one with `prevRoot` = v1 root succeeded at on-chain seq 2, which maps to desk seq 4. `anchor/lib.test.mjs` 7/7 (mapping incl. refusal of bad bases).

## Cutover runbook (Oracle, user `unykorn-anchor`)
1. `sudo systemctl stop unykorn-anchor.timer` and confirm `unykorn-anchor.service` is inactive. The daily checkpoint timer reads only. It can stay on, but it must not run during the switch (06:00 UTC).
2. Install the new `core.mjs`, `checkpoint-base.mjs`, `lib.mjs` and `deploy-registry-v2.mjs` into `/opt/unykorn-chain/anchor` (back up the old files first). Install `contracts/out/AnchorRegistry.sol/AnchorRegistry.json` next to them and point `REGISTRY_ARTIFACT` at it.
3. Run `--dry-run` and compare the plan with v1 on chain. Then run it for real as `unykorn-anchor` with `ANCHOR_KEYSTORE` and `ANCHOR_SECRETS_DIR` set. It must print `"ok": true`.
4. Add `Environment=ANCHOR_REGISTRY=<v2>` and `Environment=ANCHOR_SEQ_BASE=<seq_base JSON>` with a drop-in for `unykorn-anchor.service` and `unykorn-checkpoint.service`. Run `daemon-reload`.
5. Run `sudo systemctl start unykorn-anchor.service` once. Check the journal (`batch #N+1 (on-chain seq 2)`), and check that the desk/ledger root of the new row equals `latestRoot` on v2 and its `prev_root` equals the v1 root. Then `sudo systemctl start unykorn-anchor.timer`.
6. Deploy the explorer, then check that `proof.unykorn.org/api/overview` serves `registry` = v2 and `previous_registries` = [v1].

**Rollback:** remove the drop-ins, `daemon-reload`, restore the backed-up files. The service writes to v1 again (its chain head is untouched). Any desk rows written while on v2 stay valid history with `contract` = v2.
