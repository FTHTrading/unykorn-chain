# ADR-0007: UNY node disk growth on the Oracle rail host: WAL accumulation first, pruning second

- **Status:** Proposed (the one-off rolling restart of 2026-11-01 18:09Z is done under its own receipt; everything else here needs Kevan's decision)
- **Date:** 2026-11-01 (amended same day after the restart; file name kept from the first draft)
- **Deciders:** Kevan, Claude (Operator)
- **Scope:** UnyKorn Chain Beta, host `unykorn-rail-01` (Oracle)
- **FORGE-CLASS:** entity=UnyKorn LLC sec=HIGH claims=NONE custody=NONE hearth=TOUCHES chain=READ surface=INTERNAL
- **Brief:** `C:\UnyKorn-Sync\war-room\orchestrator\dispatch\BRIEF-rail-uny-prune-2026-11-01.md` (measurements, Option B commands, stop conditions)
- **Restart receipt:** `RECEIPT-rail-uny-wal-restart-2026-11-01.md` in the same dispatch folder (written by the session that ran it)

## Context
`unykorn-rail-01` (50 GB boot volume) runs `uny-validator@1..4` and `uny-rpc`, all `--state-pruning archive`, plus four Besu
nodes. At 17:59Z 2026-11-01 free space was 5.83 GB and falling 7.6–7.9 GB/day (about 18 h to zero). The boot-volume grow is
blocked until Oracle resets Kevan's console MFA. The 2026-10-31 disk plan's Option B was to prune `v2..v4`.

Measured on the host (sources and arithmetic in the brief, Section 0):
- The five UNY nodes started together at 2026-10-31 23:17:30Z and were about 98% of the growth.
- **The growth was RocksDB write-ahead-log (WAL) files that are never recycled:** 5.53 GB across the five dirs, none deleted
  since start, +67 MB/h per node (1.62 GB/day/node). The busy column (`col8`, one 2 MiB-memtable flush every ~4 min) is not
  the state column; the state column (`col1`, 230 MiB memtable) had flushed zero times, so it pins the oldest WAL and RocksDB
  keeps every later one.
- RocksDB's forced-flush limit here is `max_total_wal_size`=0 → 4 × Σ(write_buffer_size × max_write_buffer_number) =
  4 × 1,683,488,768 = 6.73 GB per node (rule: RocksDB option comment, Sources; multiplier not checked against this binary's
  RocksDB version: UNVERIFIED). Five nodes at that limit exceed the disk, so the disk fills first.
- Sustained growth without the WAL is small: ≈ 82 MB/day/node of `col8` SST (≈ 0.4 GB/day for five); lifetime average of the five
  dirs 0.89 GB/day. Live state is 2,604 keys.
- The node refuses to change state-pruning mode on an existing db (`--help`): archive → pruned means delete the db and resync.

**Outcome of the stopgap (18:09:48Z–18:12:18Z, one node at a time, approved by Kevan):** WAL per node 1.15–1.31 GB → 90–280 KB
(rpc 661 MB → 91 KB); free space 5,765,013,504 → 11,157,622,784 B (+5.39 GB); every node rejoined with peers 6–8 and advancing
finality within 20–35 s, `NRestarts=0`, no panics or DB errors; finality 319,364 → 319,387, peers 8 after. This confirms the
WAL, not state history, was the bulk of the growth. It is a reset, not a fix: the refill rate measured before it was
1.62 GB/day/node, 7.6 GB/day for the five (88,385 B/s). From 11.16 GB free that is ≈ 35 h to zero and ≈ 29 h to the 2 GB stop
line if the rate is unchanged (derived; verify with a fresh reading before relying on it).

## Decision (proposed)
1. **Primary finding:** the disk loss is un-recycled WAL on the five UNY nodes. Treat it as the thing to fix, not archive state.
2. **Stopgap now (done once, repeat as needed):** rolling restart, one node at a time (candidate C below).
3. **Lasting fix:** pilot candidate A (smaller `--db-cache`) on one validator, measure WAL over ≥ 12 h, and rehearse candidate B
   (ParityDB) locally; choose with Kevan from the measurements. Until one of them is proven, run C on a schedule or by hand.
4. **Pruning (Option B in the old plan):** kept as a secondary alternative; not recommended now (small one-time gain, three
   resyncs, no effect on the WAL). If Kevan wants it, the brief has the full procedure. `uny-validator@1` and `uny-rpc` stay
   archive either way (founder flag F-P1).

## Candidates for a lasting fix

### A. Smaller `--db-cache` (flush sooner so the WAL recycles)
- **Changes:** add `--db-cache <MiB>` to the unit (per-instance drop-in; the template is shared). Intended effect: smaller
  column write buffers, so `col1` flushes much sooner, the oldest WAL is released, and RocksDB's forced-flush limit
  (4 × Σ buffers) drops with it. If `col1`'s 241,434,624 B buffer scaled linearly with a 8× smaller cache, Σ would fall from
  1.68 GB to roughly 0.4 GB and the limit from 6.7 GB to about 1.6 GB per node (derived under that assumption).
- **Cost:** less database cache (slower reads, more flushes and compactions); memory is capped by `MemoryMax` (validators
  1500M, rpc 1200M).
- **Reversal:** remove the drop-in, `daemon-reload`, restart the node. No data migration; RocksDB options are re-applied at open.
- **UNVERIFIED:** the mapping from `--db-cache` to per-column `write_buffer_size` (the help says only "Limit the memory the
  database cache can use"); that `col1` is the WAL pin; the resulting WAL plateau; effect on block import and memory. A pilot on
  one validator answers all of these from its RocksDB `LOG` (flush counts, oldest WAL file) within hours.

### B. ParityDB (`--database paritydb`)
- **Changes:** a different storage engine. It cannot open a RocksDB directory, so each node needs a fresh db and a full resync
  (≈ 34 min central estimate per node; basis in the brief), one node at a time under the 6-of-8 rule.
- **Reversal:** resync with RocksDB. A ParityDB directory cannot be converted in place; a deleted RocksDB archive db is rebuilt
  only by a resync in archive mode.
- **UNVERIFIED:** that ParityDB has no equivalent log or space growth on this chain; disk per node; behaviour of a validator on
  it (the binary's help lists `paritydb`, `auto` and a deprecated `paritydb-experimental`). Needs a local rehearsal first.

### C. Scheduled rolling restart (stopgap)
- **Changes:** nothing in the node configuration; a timer or runbook restarts `uny-validator@1..4` and `uny-rpc` one at a
  time, each only after the previous one shows peers ≥ 6 and finality advancing. Every 12 h would hold WAL at about 0.8 GB per
  node (1.62 GB/day × 0.5 day, derived), ≈ 4 GB for five.
- **Evidence:** worked on 2026-11-01 (outcome above): +5.39 GB, no incident.
- **Reversal:** disable the timer; nothing to undo on the nodes.
- **UNVERIFIED:** safety of an unattended run (needs the stop conditions of the brief's Section 7 coded as guards, and a rule
  that no AWS validator is down); whether the WAL refill rate stays at 1.62 GB/day; each restart drops the node for 20–35 s
  (7 of 8 authorities during that time).

## Other alternatives
- **Option B: prune `v2..v4` to `--state-pruning 1000 --blocks-pruning archive-canonical`.** Per-instance drop-ins, delete each
  `chains/unykorn_beta/db`, resync from v1 and rpc. One-time gain estimated at 0.8–2.9 GB for three nodes (UNVERIFIED until one
  node is measured); does not change the WAL. Reversible only by a resync in archive mode. Full procedure: brief Sections 1–11.
- **Keep everything archive and grow the boot volume to 150 GB.** Safest for the chain's history and still the right end
  state, but blocked by the Oracle MFA reset; it does not stop WAL accumulation either, which RocksDB would bound only at
  6.73 GB per node (≈ 33 GB for five).
- **Warp sync for any resync.** Smaller on disk; peers' warp support is UNVERIFIED and it leaves no historical bodies.
  Fallback only.

## Consequences
- The next runway estimate starts from 11.16 GB free at 18:12Z, not from 5.8 GB.
- Until A or B is proven, the WAL refills; the restart (C) must be repeated, at the latest before free space nears 4 GB.
- This ADR is amended by a successor ADR when a pilot reports; it is not edited then.

## Sources
- Node help text and binary strings, live on the rail (`unykorn-node` 0.0.0-72284b37a23): `--state-pruning` ("can only be set
  on the first creation of the database"), `--blocks-pruning`, `--sync`, `--db-cache`, `--database`.
- RocksDB `max_total_wal_size` default rule (0 → 4 × Σ write_buffer_size × max_write_buffer_number; multi-column-family only;
  forces flush of the column families holding the oldest WAL):
  <https://git.nextgraph.org/NextGraph/rocksdb/commit/e5b34f5867ad5d4b411020a8c7d2f41952b1ba84>
- Rail RocksDB `LOG` of `uny-validator@2` (options dump, flush events, recovery lines) and file listings, read 2026-11-01.
- `docs/ops/aws-node-use1.md:74` (UNY sync from genesis to 9,340 blocks in about a minute): the only measured import rate.
- Restart outcome numbers: message from the session that ran the restart, 2026-11-01; receipt pending in the dispatch folder.

## Related
[[ADR-0004-validator-decentralization]]; founder flag F-P1 in `.forge/founder-flags.md`
