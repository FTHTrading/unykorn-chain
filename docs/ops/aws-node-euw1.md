# AWS node `unykorn-node-euw1`: third location for both UnyKorn chains

> **Superseded in part (2026-10-11 ~06:25Z), see `aws-node-b.md`.** The EVM validator set is now
> 2/2/2 = Oracle n1, n2 + Virginia `use1`, `use1b` + Ireland `euw1`, `euw1b` (n=6, quorum 4). Oracle
> n3 was voted out at block 38968 and runs as a follower. Sections 3–5 and the rollback table in
> section 8 describe the earlier 3/1/1 state. Use the rollback table in `aws-node-b.md` section 7.

Status (2026-10-11 ~05:30Z): REAL, running. Kevan approved ("proceed full access"). It is built the same
way as `unykorn-node-use1` (see `aws-node-use1.md`), and those safety rules apply here as written. This
file covers only what is different, plus the new EVM validator layout. Everything below was done and
checked on this date.

| | EVM chain (Besu QBFT, chainId 37332) | UNY chain (Polkadot SDK, `unykorn_beta`) |
|---|---|---|
| Ireland role | **Validator** since block 37150 | **Follower** (non-validator). UNY validators, sudo and the anchor service were not touched |
| Service | `unykorn-chain-euw1` | `uny-euw1` |
| Data | `/opt/unykorn-chain/euw1/data` (700, `besu`) | `/var/lib/unykorn-uny/f1` (700, `uny`) |
| Node key | `/opt/unykorn-chain/euw1/data/key` (600; Besu created it on first start on this box; never printed or copied) | `/var/lib/unykorn-uny/f1/node.key` (600; made on the box with `key generate-node-key`) |
| Identity | address `0x74b56b7b406a8839051285e86bcdb62cc482a35c`, enode `b54601f8…248a@100.71.174.86:30303` | peer id `12D3KooWAPQ5ucFMP6KXB6pqeNAiLb3rnfjDWAUHyhNDdFqZT15U` |
| P2P | 100.71.174.86:30303 (Tailscale IP only), discovery off. Static peers: the 4 Oracle nodes **and Virginia** `100.80.117.22:30303` | 100.71.174.86:30433 (Tailscale IP only), mDNS off. Boot/reserved: Oracle `uny-rpc`; extra bootnode: Virginia `uny-aws1` |
| RPC | 127.0.0.1:8545 `ETH,NET,WEB3,QBFT` (QBFT is on localhost only, so this node can vote) | 127.0.0.1:9944, safe methods |
| Limits | MemoryMax 1300M, heap -Xmx640m, Restart=on-failure | MemoryMax 1100M, Restart=on-failure |

Host: AWS eu-west-1a, `i-0199c42910ae29fc0`, t4g.medium (2 vCPU, 3.8 GB RAM, no swap), Ubuntu 24.04.5
arm64, Tailscale `100.71.174.86`. sshd listens on 0.0.0.0:22. A probe from the laptop to the public IP
`34.251.144.82` found ports 22, 30303, 30433, 8545 and 9944 all closed or filtered. The security
group was not read; that came from the probe only.

## 1. Artifacts (copied from Oracle `100.81.127.25` 2026-10-11, sha256 match)

The files were streamed Oracle → laptop → Ireland as a tar pipe, then checked on Ireland before install.

| Item | Path | sha256 |
|---|---|---|
| Besu 24.12.2 `bin/` + `lib/` (284 files) | `/opt/unykorn-chain/besu` | per-file list identical to Oracle. Manifest digest `f3553f29…4be9` = `find bin lib -type f \| LC_ALL=C sort \| xargs sha256sum \| sha256sum`, the same on both hosts |
| EVM genesis | `/opt/unykorn-chain/genesis.json` | `dec0227c…d0d2` |
| UNY node | `/opt/unykorn-uny/bin/unykorn-node` | `a15fab32…e3e4` |
| UNY chain spec | `/opt/unykorn-uny/beta-raw.json` | `4453c569…8df8` |
| Java | apt `openjdk-21-jre-headless` 21.0.12.1+1-1~24.04.4 | same build as Oracle |

The tree digest `dcd480be…ecaa` in `aws-node-use1.md` was made with a recipe that is not written
down, so it could not be reproduced. Use the manifest recipe above from now on.

Doc correction: `aws-node-use1.md` shortens Virginia's enode as `e79809bc…d732`. Its full public key,
exported on Virginia with `besu public-key export`, ends in `…36bf`
(`e79809bc0a52…c236bf`). Its address `0x664e7dc0…d27a` was checked from the same key file. The key is
correct; the shortened form in that doc is wrong.

## 2. Sync verification

- EVM sync from genesis took under 2 minutes. At block 37071 Oracle and Ireland had the same hash
  `0xaf2669cc…02ed` and stateRoot `0x8e929783…a526`. Ireland peers: 5 (4 Oracle + Virginia).
- UNY sync took about 2 minutes. At finalized block 9636 both had hash `0x5b92e598…b47a`. Peers: 6.
- After every step, the same check ran again. Hashes still matched at 37135, 37182 and 37236 (EVM)
  and at 9665 and 9683 (UNY). `desk.unykorn.org/api/chain-health` and
  `chain.unykorn.ai/api/uny-health` returned `ok:true`. UNY runtime stayed spec 100.

## 3. EVM validator changes

| | Block | Hash | Set |
|---|---|---|---|
| Before | 37139 | `0xd72d8eb9…c55c` | 5: Oracle n1 `0x5a3e219c…3303`, n2 `0x6472d1b8…1a8b`, n3 `0xffa62f5e…118b`, n4 `0xffd20130…4f79`, Virginia `0x664e7dc0…d27a` |
| Ireland voted in (n2, n3, n4 voted, 3 of 5) | 37150 | `0xbdd72d1a…1c38` | 6. Over blocks 37152–37181 each of the 6 proposed 5 |
| Oracle n4 voted out (n2, n3, n4, Ireland voted, 4 of 6) | 37208 | `0x51d06456…2a9a` | **5: n1, n2, n3, Virginia, Ireland.** Over blocks 37209–37238 each of the 5 proposed 6. Average block time 2.0 s |

All pending votes were then discarded on n2, n3, n4 and Ireland, and `qbft_getPendingVotes` returned
`{}` on each. Oracle n4 (`unykorn-chain@4`, RPC 127.0.0.1:8548) **is still running as a non-validator
follower**. Its votes no longer count.

Node address map (from `eth_coinbase` on each node): n1 `0x5a3e219c…3303` (RPC 100.81.127.25:8545, no
QBFT API), n2 `0x6472d1b8…1a8b` (:8546), n3 `0xffa62f5e…118b` (:8547), n4 `0xffd20130…4f79` (:8548).

## 4. Quorum math and why 3/1/1

Besu QBFT needs `q(n) = ceil(2n/3)` commit seals per block. A validator vote passes with
`floor(n/2) + 1` votes.

| Layout (Oracle/Virginia/Ireland) | n | Block quorum | Can Oracle make blocks alone? | Keeps going if | Stops if |
|---|---|---|---|---|---|
| 4/1/0 (before) | 5 | 4 | **yes** (4 ≥ 4) | any 1 node is down; Virginia is down | Oracle is down; any 2 Oracle processes are down |
| 4/1/1 (option A) | 6 | ceil(12/3) = 4 | **yes** (4 ≥ 4) | any 2 nodes are down; both AWS nodes are down | Oracle host is down (2 < 4); 3 nodes are down |
| **3/1/1 (chosen)** | 5 | ceil(10/3) = 4 | **no** (3 < 4): every block needs an AWS signature | any 1 node is down | Oracle host is down (2 < 4); both AWS are down (3 < 4); 1 Oracle + 1 AWS are down |
| 2/2/2 (target) | 6 | 4 | no (2 < 4) | any whole location is down (4 = 4) | 3 nodes are down across locations |

Why 3/1/1 is the safer choice:

1. With 4/1/1, one machine (Oracle) holds a full block quorum. If that host is compromised or
   misconfigured, it can make, censor or reorder blocks with no check from AWS. The two AWS
   validators add nothing to safety; they help only when an Oracle process fails. With 3/1/1, Oracle
   cannot finalize anything without at least one AWS validator co-signing. This follows ADR-0004
   ("no operator above one third" as the direction) and the earlier runbook note: move Oracle
   validators out, do not add more.
2. Both layouts already halt if the Oracle host goes down, so 3/1/1 does not add a new location-level
   failure.
3. The cost is liveness margin. 4/1/1 survives any 2 node failures. 3/1/1 survives only 1. The chain
   stops if both AWS nodes go down, or if one Oracle process and one AWS node are down at the same
   time.

Risk that remains with one location (stated plainly):

- **Oracle still has a blocking set.** Losing the Oracle host (3 validators) halts the EVM chain.
  It also holds a vote majority, 3 of 5, so it can propose validator-set changes. Those changes still
  need blocks, and every block needs an AWS commit seal. An honest AWS node signs any valid block,
  though, so an Oracle with bad intent could still push a set change through over time. Only 2/2/2 or
  wider fixes this.
- **The UNY chain is unchanged.** All 4 Aura/GRANDPA authorities are on Oracle (spec 100). Adding
  authorities waits on the spec 101 upgrade (`aws-node-use1.md` section 5). Another agent owns that
  work.

**Operating rule (new):** before restarting any EVM validator (Oracle n1, n2, n3, Virginia or
Ireland), confirm that **every other** validator is up and proposing. With 3/1/1 the chain has a
margin of exactly one node. Check `/var/lib/unykorn-health/status.json` on both AWS hosts and look
for `evm_aws_validator_proposing.ok`. Restarting Oracle n4 has no effect on consensus.

## 5. Next nodes to reach 2/2/2 (recommendation; nothing below is done)

1. Add a second validator in each AWS region on its **own instance**, in a different AZ from the
   first (for example eu-west-1b and us-east-1a, t4g.medium). A second Besu on the existing hosts does
   not fit: the RAM caps already use 2.4 of 3.8 GB with no swap, and two validators on one host add
   no fault tolerance.
2. Vote each new node in, one at a time, then vote out one more Oracle validator (n3). The order goes
   3/1/1 → 3/2/1 (n=6, q=4) → 3/2/2 (n=7, q=5) → 2/2/2 (n=6, q=4). At every step no single location
   reaches quorum.
3. At 2/2/2 any one location can fail and the chain keeps going (4 = 4), but with zero spare. For a
   spare, add a 4th location or provider and run 2/2/2/1 (n=7, q=5; any location down leaves at
   least 5). That also meets ADR-0004's "≥ 7 validators, ≥ 2 providers" target. Independent
   operators are still needed before any decentralization claim.

Cost: about $28/month per extra t4g.medium + 48 GB gp3 instance. List price is UNVERIFIED, carried
over from `aws-node-use1.md`.

## 6. Health timer

`unykorn-node-health.timer` runs every 5 minutes (OnBootSec 3 min) as user `unykorn-health`. It runs
`/opt/unykorn-health/check.py`, which is Virginia's script with two changes: `AWS_VALIDATOR =
0x74b56b7b…a35c` and user agent `(aws-euw1)`. It compares local Besu and UNY heads and hashes
against Oracle, and checks that Ireland proposed at least one of the last 25 blocks. Output goes to
`/var/lib/unykorn-health/status.json`. Exit 1 marks the unit failed. The first run, at 05:26:48Z,
returned `ok:true`.

```sh
ssh ubuntu@unykorn-node-euw1 'cat /var/lib/unykorn-health/status.json; systemctl is-failed unykorn-node-health.service'
```

## 7. Resources (measured 2026-10-11 05:27Z, about 10 min after start)

| | Value |
|---|---|
| RAM used (host) | 1,051 / 3,824 MB (Besu 359 MB, UNY 367 MB) |
| Disk | 3.5 / 48 GB (Besu data 158 MB, UNY 45 MB) |
| Load | 0.09 (2 vCPU, t4g burstable) |
| Listeners | 127.0.0.1: 8545, 9944, 9615. Tailscale IP: 30303, 30433. 0.0.0.0:22 (sshd) |

## 8. Rollback (newest step first)

| Step | Rollback |
|---|---|
| Health timer | `sudo systemctl disable --now unykorn-node-health.timer` on Ireland |
| Oracle n4 voted out | Re-add n4 with 3 of 5 votes from validators that have the QBFT API: n2 (:8546), n3 (:8547) and Ireland (127.0.0.1:8545 on euw1). Call `qbft_proposeValidatorVote ["0xffd201305ef30baf9b20fde0b9548b15f49e4f79", true]`, wait for `qbft_getValidatorsByBlockNumber latest` to list 6, then run `qbft_discardValidatorVote` on each. n4 is already running and synced. |
| Ireland voted in | **First re-add n4 (row above)**, so 6 validators. Then vote Ireland out with 4 of 6: n2, n3, n4 (:8548) and Ireland, using `qbft_proposeValidatorVote ["0x74b56b7b406a8839051285e86bcdb62cc482a35c", false]`. Wait for the set to list 5, discard votes, and only then stop `unykorn-chain-euw1`. **Never** stop Ireland while it is a validator and any other validator is down. |
| QBFT API on Ireland | Edit `/etc/systemd/system/unykorn-chain-euw1.service` from `--rpc-http-api=ETH,NET,WEB3,QBFT` back to `ETH,NET,WEB3`, run `daemon-reload`, then restart. While Ireland is a validator, restart only when all 4 others are proposing. |
| UNY follower | `sudo systemctl disable --now uny-euw1` (no consensus effect) |
| EVM follower | `sudo systemctl disable --now unykorn-chain-euw1` (only after Ireland is voted out) |
| Full removal | After the rows above: `sudo rm /etc/systemd/system/{unykorn-chain-euw1,uny-euw1,unykorn-node-health}.* && sudo systemctl daemon-reload`. Data dirs can stay; they hold the node keys. |

No Oracle file and no Virginia file was edited for this node. The only Oracle and Virginia actions were
RPC calls: votes and discards on n2–n4, plus a read-only public-key export on Virginia. So
`~/chain-backups/` needed no new snapshot.

After every rollback step: Oracle n1 `eth_blockNumber` is advancing, UNY best and finalized are
advancing, and both public health URLs return `ok:true`.
