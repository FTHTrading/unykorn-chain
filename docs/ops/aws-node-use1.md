# AWS node `unykorn-node-use1`: second location for both UnyKorn chains

> **Superseded in part (2026-10-11 ~05:30Z), see `aws-node-euw1.md`.** The EVM validator set is now
> 5 = Oracle n1, n2, n3 + Virginia + Ireland (`0x74b56b7b…a35c`). Oracle n4 was voted out at block
> 37208 and runs as a follower. The quorum notes in section 4 and the "vote AWS out from nodes 2–4"
> rollback in section 6 are out of date: n4's votes no longer count. Use the rollback table in
> `aws-node-euw1.md` section 8. Virginia's enode ends in `…36bf`, not `…d732`.

Status (2026-10-11 ~05:00Z): REAL, running. Kevan approved spreading validators across locations
(relayed through the Operator). Everything below was done and verified on this date unless marked
PLANNED.

| | EVM chain (Besu QBFT, chainId 37332) | UNY chain (Polkadot SDK, `unykorn_beta`) |
|---|---|---|
| AWS role | **Validator** (5th of 5) since block 36375 | **Follower** (non-validator). Authority add is PLANNED, needs sudo (see section 5) |
| AWS service | `unykorn-chain-aws1` | `uny-aws1` |
| Data | `/opt/unykorn-chain/aws1/data` (700, `besu`) | `/var/lib/unykorn-uny/f1` (700, `uny`) |
| Node key | `/opt/unykorn-chain/aws1/data/key` (600, generated on AWS, never copied) | `/var/lib/unykorn-uny/f1/node.key` (600, generated on AWS) |
| Identity | address `0x664e7dc076c0ec4de2f1b2dcae873793350dd27a`, enode `e79809bc…d732@100.80.117.22:30303` | peer id `12D3KooWJvS9MniLcugu5hSUtHDaxZ8pCgvzkNgyMfw8tF5EGK4j` |
| P2P | 100.80.117.22:30303 (Tailscale IP only), discovery off, static peers = 4 Oracle nodes | 100.80.117.22:30433 (Tailscale IP only), mDNS off, boot/reserved = Oracle `uny-rpc` |
| RPC | 127.0.0.1:8545 ETH,NET,WEB3 | 127.0.0.1:9944, safe methods |
| Limits | MemoryMax 1300M, heap -Xmx640m, Restart=on-failure | MemoryMax 1100M, Restart=on-failure |

## 1. Topology

```
            Tailscale (100.64.0.0/10), no public ports anywhere
  Oracle unykorn-rail-01 100.81.127.25            AWS unykorn-node-use1 100.80.117.22
  (Ampere A1, also runs the x402 rail)            (t4g.medium, us-east-1c, i-097ab2af315888a49)
  ┌──────────────────────────────────┐            ┌─────────────────────────────────┐
  │ Besu  unykorn-chain@1..4 (val.)   │◄──p2p────►│ Besu unykorn-chain-aws1 (val.)  │
  │       p2p *:30303-30306           │            │      p2p 100.80.117.22:30303    │
  │ UNY   uny-validator@1..4 (auth.)  │◄──p2p────►│ UNY  uny-aws1 (follower)        │
  │       p2p 127.0.0.1:30433-30436   │  (outbound │      p2p 100.80.117.22:30433    │
  │ UNY   uny-rpc (read node)         │  dials +   │                                 │
  │       p2p 127.0.0.1:30437 AND     │  uny-rpc)  │ unykorn-node-health.timer (5m)  │
  │           100.81.127.25:30437     │            └─────────────────────────────────┘
  └──────────────────────────────────┘
```

Firewalls: Oracle host iptables accepts only 22 + `tailscale0` (unchanged). AWS has no public
inbound in its security group; every listener is bound to 127.0.0.1 or the Tailscale IP.

## 2. What changed on Oracle (all backed up in `~/chain-backups/20261011T045100Z/`)

1. `uny-rpc.service`: added `--listen-addr /ip4/100.81.127.25/tcp/30437` (the non-validator read
   node; no validator restarted for UNY).
2. `unykorn-chain@.service`: `--rpc-http-api=ETH,NET,WEB3` became `--rpc-http-api=${RPC_API}`.
   `node1.env` has `RPC_API=ETH,NET,WEB3` (its RPC is on the Tailscale IP, unchanged surface).
   `node2..4.env` have `RPC_API=ETH,NET,WEB3,QBFT`. Their RPC binds 127.0.0.1 only. Nodes 2, 3 and 4
   were restarted one at a time, and each rejoined within 10 s. QBFT stays enabled on localhost
   for future validator votes. To restore the security-review posture, see section 6.
3. Besu needed no Oracle change: nodes 1–4 already listen on all interfaces for p2p, and iptables
   admits only Tailscale.

## 3. Artifacts on AWS (verified against Oracle 2026-10-11)

| Item | Path | sha256 |
|---|---|---|
| Besu 24.12.2 tree (bin + lib, dotfiles excluded) | `/opt/unykorn-chain/besu` | tree digest `dcd480be…ecaa` (= Oracle) |
| EVM genesis | `/opt/unykorn-chain/genesis.json` | `dec0227c…d0d2` |
| UNY node | `/opt/unykorn-uny/bin/unykorn-node` | `a15fab32…e3e4` |
| UNY chain spec | `/opt/unykorn-uny/beta-raw.json` | `4453c569…8df8` |
| Java | apt `openjdk-21-jre-headless` 21.0.12.1 | same build as Oracle |

The memory note's Besu digest `8d027dbb…` refers to the original laptop artifact. It could not be
reproduced from the files on Oracle (UNVERIFIED what it hashed). The AWS copy was checked file by
file against the tree Oracle is running.

## 4. Verification record (2026-10-11)

- EVM sync from genesis took about 1 minute. At height 36096 both nodes reported hash
  `0x0832f922…fce3` and stateRoot `0x8e929783…a526`.
- UNY sync took about 1 minute. At height 9340 both reported hash `0x4046b76a…6256` and state
  `0xe0194b76…465d`. Genesis `0x62592c99…1997d`.
- EVM validator set at block 36291 (4): `0x5a3e219c…3303`, `0x6472d1b8…1a8b`, `0xffa62f5e…118b`,
  `0xffd20130…4f79`.
- Votes `qbft_proposeValidatorVote(0x664e7dc0…d27a, true)` from nodes 2, 3 and 4. The 5-validator
  set first appears at block 36375 (`0xd6fd02b6…5fde`). Pending votes were then discarded on all
  three. In the last 15 blocks each of the 5 validators proposed 3.
- After every step: node1 `eth_blockNumber` was advancing, UNY best and finalized were advancing,
  and `desk.unykorn.org/api/chain-health` and `chain.unykorn.ai/api/uny-health` returned 200 ok.

**QBFT quorum changed.** With 5 validators the quorum is 4. If the AWS validator is down, all 4
Oracle validators must be up. **Before restarting any Oracle Besu validator, confirm the AWS node
is up and proposing** (`/var/lib/unykorn-health/status.json`, `evm_aws_validator_proposing`).
Oracle remains a single point of failure: it holds 4 of 5 votes. Real fault tolerance needs a
majority of validators off Oracle (ADR-0004 path). That means moving Oracle validators out, not
adding more.

A second AWS validator was **not** added. RAM limits are 1300M (Besu) + 1100M (UNY) on a 3.8 GB
host with no swap, and a second Besu needs about 1.1 GB more. A second validator on the same host
also adds no fault tolerance.

## 5. UNY authority on AWS (PLANNED, needs Kevan's sudo key)

The beta runtime is spec 100: 4 Aura and 4 GRANDPA authorities fixed at genesis, with no session
pallet. No call can add an authority without a runtime upgrade. The prepared path is spec 101
(`unykorn-substrate` commit `07f0af0`, `unykorn/docs/validator-set-upgrade.md`). It adds
`pallet-session` and `pallet-validator-set` and was rehearsed locally at 25/25. It was never
submitted to beta.

Steps (items marked SUDO need the key in the laptop volume `unykorn-build:/work/uny-beta/secrets.json`):

1. Read-only pre-checks (done 2026-10-11): spec 100, `AuraApi_authorities` = 4,
   `GrandpaApi_grandpa_authorities` = 4, finality healthy.
2. Per the artifacts README, rebuild the 101 wasm reproducibly (srtool or
   `--features on-chain-release-build`). Confirm that its blake2-256 matches what will be submitted
   (current artifact `0x0dae37dc…4fdb`).
3. **SUDO:** `sudo.sudoUncheckedWeight(system.setCode(wasm), {refTime:0, proofSize:0})`, or
   `system.authorizeUpgrade(hash)` followed by `applyAuthorizedUpgrade`. Verify spec 101,
   `session.validators` = 4, and best and finalized moving across the upgrade and the first rotation.
4. On AWS: make the validator account. Generate an sr25519 account in a keystore file on AWS
   (600, user `uny`), never copied off the box. Then restart `uny-aws1` with `--validator` and,
   temporarily, `--rpc-methods unsafe` on 127.0.0.1. Call `author_rotateKeysWithOwner(<account>)`.
   That stores the Aura and GRANDPA keys in the AWS keystore and returns only public keys plus the
   ownership proof. Put `--rpc-methods safe` back.
5. **SUDO** (on-chain value transfer): fund the AWS account with enough UNY for fees, for example
   1 UNY from treasury via `balances.transferKeepAlive`, or `sudo(balances.forceSetBalance)`.
6. On AWS: sign `session.setKeys(keys, proof)` with the AWS account. This needs a small
   @polkadot/api 17.0.1 script run on AWS so the key never leaves.
7. **SUDO:** `sudo(validatorSet.addValidator(<aws account>))`. It takes effect at the start of
   session i+2, which is 10–20 minutes at `SessionPeriod` = 100 blocks.
8. Verify: Aura authorities = 5, GRANDPA set id +1 with 5 authorities, AWS authoring about 1 slot
   in 5, finality still advancing. GRANDPA then needs 4 of 5, the same caveat as section 4.

Optional hardening before step 7: let the AWS node reach the Oracle validators directly. Add a
Tailscale `--listen-addr` to `uny-validator@N` one at a time, restarting a validator only while
the other 3 finalize. Today the validators dial out to AWS, and AWS sees 5 peers.

## 6. Operations and rollback

Health on AWS (every 5 minutes, journal plus status file, exit 1 means the unit is failed):

```sh
ssh ubuntu@unykorn-node-use1 'cat /var/lib/unykorn-health/status.json; systemctl is-failed unykorn-node-health.service'
```

Stop or start on AWS:

```sh
sudo systemctl stop unykorn-chain-aws1     # EVM: chain keeps going ONLY if all 4 Oracle validators are up
sudo systemctl stop uny-aws1               # UNY follower: no consensus effect
sudo systemctl start unykorn-chain-aws1 uny-aws1
```

Rollback, newest step first:

| Step | Rollback |
|---|---|
| Health timer | `sudo systemctl disable --now unykorn-node-health.timer` on AWS |
| AWS added as EVM validator | From 3 of nodes 2–4 on Oracle: `curl -s -H content-type:application/json -d '{"jsonrpc":"2.0","id":1,"method":"qbft_proposeValidatorVote","params":["0x664e7dc076c0ec4de2f1b2dcae873793350dd27a",false]}' http://127.0.0.1:854{6,7,8}`. Wait until `qbft_getValidatorsByBlockNumber latest` lists 4, run `qbft_discardValidatorVote` on each, and only then stop `unykorn-chain-aws1`. **Never** stop the AWS node first while it is a validator and an Oracle validator is also down. |
| QBFT API on nodes 2–4 | `sudo sed -i 's/^RPC_API=ETH,NET,WEB3,QBFT$/RPC_API=ETH,NET,WEB3/' /etc/unykorn-chain/node{2,3,4}.env`, then restart nodes 2, 3 and 4 **one at a time** (AWS validator must be up), waiting for each to match node1's height. For a full revert, `sudo cp ~/chain-backups/20261011T045100Z/unykorn-chain@.service /etc/systemd/system/ && sudo systemctl daemon-reload`, then restart nodes one at a time. |
| uny-rpc Tailscale listen | `sudo cp ~/chain-backups/20261011T045100Z/uny-rpc.service /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl restart uny-rpc` (non-validator; AWS UNY follower loses its route in) |
| AWS followers | `sudo systemctl disable --now uny-aws1 unykorn-chain-aws1` (EVM only after the validator is voted out) |

After every rollback step: node1 `eth_blockNumber` is advancing, UNY best and finalized are
advancing, and both public health URLs return 200 ok.

## 7. Resource use on AWS (measured 2026-10-11 05:00Z, about 25 min after start)

| | Value |
|---|---|
| RAM used (host) | 1,085 / 3,824 MB (Besu 475 MB, UNY 376 MB) |
| Disk | 3.1 / 48 GB (chain data: Besu 84 MB, UNY 45 MB) |
| Load | 0.14 (2 vCPU). t4g is burstable (baseline 20% per vCPU), and current use is well under it |
| Monthly cost | about $24.5 for t4g.medium on-demand plus about $3.8 for 48 GB gp3, roughly $28/month. List prices UNVERIFIED (not read from the AWS bill or pricing API) |
