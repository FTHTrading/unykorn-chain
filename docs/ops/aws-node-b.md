# AWS nodes `unykorn-node-use1b` and `unykorn-node-euw1b`: EVM validator set rebalanced to 2/2/2

Status (2026-10-11 ~06:25Z): REAL, running. Kevan approved "go 2-2-2" (sent to the Operator). Both
hosts are built the same way as `unykorn-node-use1` and `unykorn-node-euw1` (see `aws-node-use1.md`
and `aws-node-euw1.md`), and the safety rules in those files still apply. This file covers only what
is new: the two nodes and the validator moves that got to 2 Oracle / 2 Virginia / 2 Ireland.
Everything below was done and checked on this date.

| | `unykorn-node-use1b` (Virginia) | `unykorn-node-euw1b` (Ireland) |
|---|---|---|
| Host | AWS us-east-1a, `i-0bba1ab9adb2763e1`, t4g.medium (2 vCPU, 3.8 GB RAM, no swap), Ubuntu 24.04.5 arm64 | AWS eu-west-1b, `i-0fa8ba40ad2ea554b`, t4g.medium, Ubuntu 24.04.5 arm64 |
| Tailscale IP | 100.102.218.92 | 100.113.99.42 |
| AZ vs the first node in the region | first Virginia node is us-east-1c, so a different AZ | first Ireland node is eu-west-1a, so a different AZ |
| EVM role | **Validator** since block 38741 | **Validator** since block 38923 |
| EVM service / data | `unykorn-chain-use1b`, `/opt/unykorn-chain/use1b/data` (700, `besu`) | `unykorn-chain-euw1b`, `/opt/unykorn-chain/euw1b/data` (700, `besu`) |
| EVM node key | `.../use1b/data/key` (600). Besu made it on first start on the box. Never printed or copied | `.../euw1b/data/key` (600). Same |
| EVM address | `0x3affd9da79699b5677e659782c5559d25b683b97` | `0x88e8c6eadb12323d50637bec3af679a31e03299e` |
| EVM enode | `enode://b8535b42…e4a84c@100.102.218.92:30303` | `enode://595ebaa4…b35286@100.113.99.42:30303` |
| EVM p2p / RPC | 100.102.218.92:30303 (Tailscale only), discovery off. RPC 127.0.0.1:8545 `ETH,NET,WEB3,QBFT` (QBFT on localhost only) | 100.113.99.42:30303, discovery off. RPC 127.0.0.1:8545 `ETH,NET,WEB3,QBFT` |
| EVM static peers | 6: Oracle n1–n4, Virginia `use1`, Ireland `euw1` | 7: the same 6 plus `use1b` |
| UNY role | **Synced follower** (no `--validator`, no session keys) | **Synced follower** |
| UNY service / data | `uny-use1b`, `/var/lib/unykorn-uny/f1` (700, `uny`) | `uny-euw1b`, `/var/lib/unykorn-uny/f1` (700, `uny`) |
| UNY node key | `/var/lib/unykorn-uny/f1/node.key` (600). Made on the box with `key generate-node-key` | same |
| UNY p2p address | `/ip4/100.102.218.92/tcp/30433/p2p/12D3KooWRD3SMiNXfKX3nzX79rUd99pGQnDJcLpyGnY5X9yFSHeA` | `/ip4/100.113.99.42/tcp/30433/p2p/12D3KooWQPkg1xvZEffLptu1fnwxrkCgYcajyYUvvcxPEMLo2YF4` |
| UNY boot / reserved | reserved + boot: Oracle `uny-rpc`. Extra bootnodes: `use1`, `euw1` | same, plus `use1b` |
| UNY RPC | 127.0.0.1:9944 (and [::1]:9944), safe methods | same |
| Limits | Besu MemoryMax 1300M, heap -Xmx640m; UNY MemoryMax 1100M; Restart=on-failure | same |
| Health timer | `unykorn-node-health.timer`, 5 min, `AWS_VALIDATOR = 0x3affd9da…3b97` | same, `AWS_VALIDATOR = 0x88e8c6ea…299e` |

The unit files copy `unykorn-chain-euw1.service` and `uny-euw1.service`, with only the name, IP,
static peers and bootnodes changed. Listeners checked with `ss -ltnp` on both hosts: 127.0.0.1 for
8545, 9944 and 9615, [::1] for 9944, the Tailscale IP for 30303 and 30433. sshd is on 0.0.0.0:22.
The AWS security groups were not read (no AWS API used). The task brief says there is no public
inbound (UNVERIFIED by this session).

## 1. Artifacts (copied from Oracle `100.81.127.25`, sha256 match)

The files were streamed Oracle → laptop → each host as one tar. They were checked in `/tmp/stage` and
again after install. Staging copies were then deleted.

| Item | Path | sha256 (Oracle = use1b = euw1b) |
|---|---|---|
| Besu 24.12.2 `bin/` + `lib/` (284 files) | `/opt/unykorn-chain/besu` | manifest `f3553f29c08abe9ca3cbb51a7d7559c5f2524f20fade9c51ed8e1727e3ba4be9` (recipe in `aws-node-euw1.md` section 1) |
| EVM genesis | `/opt/unykorn-chain/genesis.json` | `dec0227c1b37cbe0903785cdbff85961fa781ba3d79485ea83312e10172da0d2` |
| UNY node | `/opt/unykorn-uny/bin/unykorn-node` | `a15fab3226d82f2e50503dc4e82fc182ac72529165ee7ff8235671cb6590e3e4` |
| UNY chain spec | `/opt/unykorn-uny/beta-raw.json` | `4453c56960b8ea0e66d8f716d7d370e309e1efca51d8a20b5181251ae26a8df8` |
| Java | apt `openjdk-21-jre-headless` pinned to `21.0.12.1+1-1~24.04.4` | same build as Oracle |

No hash or state root mismatch came up at any step, so the HEARTH Rule 10 stop never fired.

## 2. Sync verification

| | use1b | euw1b |
|---|---|---|
| EVM synced, compared with Oracle n1 | block 38681 `0x77b4649f…7d70`, stateRoot `0x2c4cc1fb…92ba`, hash and root match, 6 peers | block 38728 `0x02e6c792…1a2c`, same stateRoot, match, 7 peers |
| UNY synced (finalized, compared with `rpc.unykorn.org/uny-beta`) | 10164 `0xff3b848b…458f`, match, 7 peers, runtime spec 101 | 10180 `0x12f47c99…f4d0`, match, 8 peers, spec 101 |
| Sync time | about 1 minute for each chain | about 1 minute |
| After the 2/2/2 change (06:25Z) | EVM 39005 match, UNY fin 10273 match, 7 / 8 peers | EVM 39009 match, UNY fin 10274 match, 7 / 8 peers |

The UNY runtime is now spec 101 (upgraded by the Operator before this work). The unchanged node
binary `a15fab32…` follows it with no problems, the same as on `use1` and `euw1`.

## 3. EVM validator changes, one at a time

Quorum rules (Besu QBFT): block quorum `q(n) = ceil(2n/3)` commit seals. A validator vote passes
with `floor(n/2) + 1` votes. Only validators with the QBFT API can vote: n2 (127.0.0.1:8546), n3
(:8547), `euw1`, `use1b` and `euw1b` (each on their own 127.0.0.1:8545). n1 and `use1` have no QBFT
API. n4 is not a validator.

| Step | Block | Hash | Set (O/V/I) | n | Block quorum | Vote majority | Votes cast | Check |
|---|---|---|---|---|---|---|---|---|
| Before | 38736 | `0x0f3bb193…8f54` | n1, n2, n3, use1, euw1 (3/1/1) | 5 | 4 | 3 | – | each of 5 proposed 6 of the last 30 |
| + use1b | **38741** | `0xaf7245ae…0b73` | + use1b (3/2/1) | 6 | ceil(12/3) = 4 | 4 | n2, n3, euw1 (3 of 5) | at 38905, each of 6 proposed 4 of the last 24 |
| + euw1b | **38923** | `0x8a7d4f5a…41b2` | + euw1b (3/2/2) | 7 | ceil(14/3) = 5 | 4 | n2, n3, euw1, use1b (4 of 6) | at 38953, each of 7 proposed 4 of the last 28 |
| − Oracle n3 `0xffa62f5e…118b` | **38968** | `0xe780dc3c…b316` | **n1, n2, use1, use1b, euw1, euw1b (2/2/2)** | 6 | 4 | 4 | n2, euw1, use1b, euw1b (4 of 7) | at 38998 (`0xe7e58e4d…5e87`), each of 6 proposed 4 of the last 24; average block time 2.0 s |

After each step, pending votes were discarded on every node that voted (and on n2–n4), and
`qbft_getPendingVotes` returned `{}` on n2, n3, n4, `euw1`, `use1b` and `euw1b`. After each step,
both public health URLs returned `ok:true`: `desk.unykorn.org/api/chain-health` ("producing blocks
and recording") and `chain.unykorn.ai/api/uny-health` ("producing and finalizing blocks").

No validator was restarted. Oracle n3 (`unykorn-chain@3`, RPC 127.0.0.1:8547) keeps running as a
non-validator follower, the same as n4. It is at the chain head and its votes no longer count.

Final address map: Oracle n1 `0x5a3e219c…3303`, n2 `0x6472d1b8…1a8b`; Virginia `use1`
`0x664e7dc0…d27a`, `use1b` `0x3affd9da…3b97`; Ireland `euw1` `0x74b56b7b…a35c`, `euw1b`
`0x88e8c6ea…299e`.

## 4. What 2/2/2 gives, and what it does not

n = 6, block quorum 4, vote majority 4.

| Failure | Validators left | Chain |
|---|---|---|
| any 1 node | 5 | keeps going |
| any 2 nodes (same location or different) | 4 = q | keeps going, **no spare** |
| **one whole location (Oracle, Virginia or Ireland)** | 4 = q | keeps going, no spare |
| 3 nodes | 3 < 4 | stops |
| one location plus one more node | 3 | stops |

- No single location can make blocks alone (2 < 4), and none can change the validator set alone
  (2 < 4).
- **Any two locations together hold both a block quorum and a vote majority (4).** So two locations
  together (for example both AWS regions, which share one AWS account and one operator) can make
  blocks and change the set without the third. Only independent operators fix that.
- **Safety:** QBFT tolerates f = floor((6−1)/3) = 1 byzantine validator. That is no better than
  n = 5. The gain is liveness across locations, not more byzantine tolerance.
- **No spare while a location is down.** For a spare, add a 4th location or provider and run
  2/2/2/1 (n=7, q=5, any location down leaves at least 5). That is also ADR-0004's "≥ 7 validators,
  ≥ 2 providers" target. All six validators are still run by one operator, so no decentralization
  claim can be made.

**Operating rule (updated):** before restarting any EVM validator (n1, n2, use1, use1b, euw1 or
euw1b), confirm that **every other** validator is up and proposing. Check
`/var/lib/unykorn-health/status.json` on all four AWS hosts (`evm_aws_validator_proposing.ok`) and
the Oracle proposer count. With all 6 up the margin is 2 nodes. If any node is already down, the
margin is 1 or less. Never take down two nodes on purpose at once. Restarting Oracle n3 or n4 has no
effect on consensus.

The UNY chain is not changed by this work. Its authorities and session keys belong to the Operator.
The two new nodes are followers only.

## 5. Health timer

This uses Ireland's `check.py` with two changes: `AWS_VALIDATOR` and the user agent (`(aws-use1b)` /
`(aws-euw1b)`). The service and timer units are copied byte for byte from `euw1`. First runs, at
06:25:25Z (use1b) and 06:25:33Z (euw1b), returned `ok:true`: EVM hash match, 4 of the last 25
blocks proposed by the node itself, UNY finalized hash match.

```sh
ssh ubuntu@100.102.218.92 'cat /var/lib/unykorn-health/status.json; systemctl is-failed unykorn-node-health.service'
ssh ubuntu@100.113.99.42  'cat /var/lib/unykorn-health/status.json; systemctl is-failed unykorn-node-health.service'
```

## 6. Resources (measured 2026-10-11 06:25Z, about 15 min after start)

| | use1b | euw1b |
|---|---|---|
| RAM used (host) | 1,253 / 3,824 MB (Besu 485 MB, UNY 465 MB by cgroup MemoryCurrent, page cache included) | 1,224 / 3,824 MB (Besu 474 MB, UNY 457 MB) |
| Disk | 3.2 / 48 GB (Besu data 85 MB, UNY 54 MB) | 3.1 / 48 GB (Besu 85 MB, UNY 51 MB) |
| Load | 0.08 (2 vCPU, t4g burstable) | 0.27 |
| Cost | about $28/month per host (t4g.medium + 48 GB gp3). List price UNVERIFIED, carried over from `aws-node-use1.md` | same |

## 7. Rollback (newest step first)

Voting helpers: on Oracle, `curl -s -H content-type:application/json -d '{"jsonrpc":"2.0","id":1,"method":"qbft_proposeValidatorVote","params":["<addr>",<true|false>]}' http://127.0.0.1:854{6,7}`.
On `euw1`, `use1b` and `euw1b`, use the same call to `http://127.0.0.1:8545`. After every set change,
wait until `qbft_getValidatorsByBlockNumber latest` shows the expected set. Then run
`qbft_discardValidatorVote ["<addr>"]` on every voter and check that `qbft_getPendingVotes` is `{}`.

| Step | Rollback |
|---|---|
| Health timers | `sudo systemctl disable --now unykorn-node-health.timer` on use1b and euw1b |
| Oracle n3 voted out | Re-add n3 (`0xffa62f5ea25781e834d332da3c270296feae118b`, true) with 4 of 6 votes: n2, euw1, use1b and euw1b. The set goes back to 7 (q=5). n3 is already running and synced. |
| euw1b voted in | From the 7-set (n3 re-added): vote `0x88e8c6eadb12323d50637bec3af679a31e03299e` false with 4 of 7 votes (n2, n3, euw1, use1b). The set goes to 6 (q=4). Only then stop `unykorn-chain-euw1b`. **Never** stop a node while it is a validator and another validator is down. |
| use1b voted in | From that 6-set: vote `0x3affd9da79699b5677e659782c5559d25b683b97` false with 4 of 6 votes (n2, n3, euw1, use1b). The set goes back to the original 5 (3/1/1, q=4). Only then stop `unykorn-chain-use1b`. |
| UNY followers | `sudo systemctl disable --now uny-use1b` / `uny-euw1b` (no consensus effect) |
| EVM followers | `sudo systemctl disable --now unykorn-chain-use1b` / `unykorn-chain-euw1b` (only after the node is voted out) |
| Full removal | After the rows above, on each host: `sudo rm /etc/systemd/system/{unykorn-chain-<n>,uny-<n>,unykorn-node-health}.* && sudo systemctl daemon-reload`. Data dirs can stay; they hold the node keys. |

Re-add n3 **first**. Do not take the "shorter" path of voting out euw1b and use1b and then re-adding
n3. It would leave a 4-set (n1, n2, use1, euw1) where only n2 and euw1 have the QBFT API. That is
2 votes, but a vote needs 3, so the set could not be changed again without restarting n1 or use1
with QBFT enabled.

No file on Oracle, Virginia (`use1`) or Ireland (`euw1`) was edited. The only actions on those hosts
were RPC calls (votes, discards, reads) and a read-only `besu public-key export` on `euw1` to get its
full enode for the static-peer files. `~/chain-backups/` needed no new snapshot. Temporary helper
scripts in Oracle `/tmp` were deleted.

Minor findings (not fixed, no consensus effect):

1. The static-peer lists on `use1` and `euw1` do not include the new nodes. Today the new nodes dial
   in, so all are connected (7 EVM peers each). The next time `use1` or `euw1` is restarted under the
   operating rule, add `use1b` and `euw1b` to `/etc/unykorn-chain/static-nodes.json` first.
   `use1b`'s list also lacks `euw1b`, for the same reason.
2. `uny-*` RPC also binds `[::1]:9944`, which is still loopback only.
