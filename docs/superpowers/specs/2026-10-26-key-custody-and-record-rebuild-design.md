# Key custody and record rebuild on UnyKorn Chain — design

- **Status:** Draft for Kevan's review (brainstorm approach A, 2026-10-26)
- **Date:** 2026-10-26
- **Deciders:** Kevan (owner), Claude (drafter)
- **Scope:** UnyKorn Chain (Rust, spec 101 → 102), the Genesis402 rail receipt issuer, the anchor and
  checkpoint writers, proof.unykorn.org. Out of scope: the XRPL accounts and the Polygon contract
  (parked as founder flag F-KC-1; see §9).

```
FORGE-CLASS: entity=UnyKorn LLC  sec=CRITICAL  claims=MARKETING  custody=NONE
             hearth=TOUCHES (receipt logs)  chain=ISSUE (sudo/council extrinsics, setCode)  surface=PUBLIC
```

## 0. Decision log

- **2026-10-26, Kevan in this thread:** approach A approved; spec approved; plan for phases 1 and 2 requested.
- **2026-10-26, relayed by the "HSBC/Future Tech holdings integration" session and CONFIRMED by Kevan in this
  thread the same day** ("Confirmed: all three keys and the Object Lock mirror in the one AWS account, GATE-11
  first. Execute the plan subagent-driven, each extrinsic and deploy on my go."): "Option A: all three keys and
  the Object Lock mirror in the one AWS account, gated on the root key fix." Consequences written into this spec: the rail receipt key moves to AWS KMS, not GCP KMS (AWS KMS
  key spec `ECC_NIST_EDWARDS25519`, signing algorithm `ED25519_SHA_512` with `MessageType: RAW`, verified
  2026-10-26 against the AWS KMS service model; the earlier "AWS lacks Ed25519" rationale was wrong and is
  withdrawn); single-account simplicity is the chosen control; GATE-11 (root access key deleted, Identity Center
  only) is the one cloud precondition for every phase that touches AWS. Three tightening points accepted:
  (1) the key-fetch path fails closed as phase 0; (2) key validity is judged at the on-chain anchor time of the
  batch that contains the receipt, never at the receipt's own timestamp; (3) Object Lock in Compliance mode on a
  dedicated bucket, short initial retention lengthened later, nothing with personal data in it.
- **Same relay:** the LinkedIn replies wait until phases 1 and 2 are live; AWS-side resources (bucket, KMS keys)
  are created by the HSBC/FTH session after GATE-11, and this workstream tells it before any AWS resource is
  created; every public sentence goes through `~/.claude/rules/11-public-posting-gate.md`.

## 1. Why

Two compliance readers asked the same question on LinkedIn (Richard Boccius, 10 Oct; Hamna Altaf, 18 Sep):
who controls the signing keys, how are they rotated, and how does an auditor rebuild the trail if UnyKorn
Chain disappears. Verified 2026-10-26 (public nodes, rail code, war-room receipts):

| Surface | Today | Label |
|---|---|---|
| Rail receipt key | one Ed25519 PEM on the Oracle host (`_ops_prove.cjs`), id `g402-key-abd1d4075c8eeded`; signing code live since 2026-09-25 (`SIGNING_SINCE`), this key file's birth time on the host 2026-09-30 (UNVERIFIED until read there); **a second copy of the same private key sits on the laptop** (`GitHub_Audit\UnyKorn-X402-aws\packages\fth-x402-site\data\prove\issuer.key.pem`, created 2026-09-13, git-ignored; key id recomputed 2026-10-26), plus 21 stray issuer keys with other ids in laptop worktrees, minted by the generate-on-missing path; `/prove/keys` lists one key and `registryEntry()` would publish a fresh key if the file vanished; `verdict()` rejects any other key id, so a rotation would fail every prior receipt | REAL, single key, two hosts |
| UNY anchor writer | sr25519 JSON keystore + password file in `/etc/unykorn-chain/anchor/` | REAL, single key |
| EVM anchor writer / registry owner | `keystore.json` on the same host; AnchorRegistry v2 owner = writer (ADR-0006, open item AR-03) | REAL, single key |
| Base checkpoint wallet | `base-checkpoint.keystore.json` + `.pw` on the same host | REAL, single key |
| UnyKorn Chain Root | `Sudo.Key` = one account `0x8057e8…7319` (storage read over chain.unykorn.ai/api/uny, spec 101); its secret is in the laptop Docker volume `unykorn-build:/work/uny-beta/secrets.json` (docs/ops/aws-node-use1.md); `Council.Members` read 2026-10-26 = empty (unseated) | REAL, single key, Council empty |
| Receipt ledger copy | `ledger.sqlite` on the rail; `ledger.backup()` has no caller; only same-host deploy backups | ABSENT |
| Base | one keccak digest per day of the EVM record chain's state (block, hash, latest root per stream) for the streams `desk`, `rail`, `agents` only (`anchor/checkpoint-base.mjs:27`); `brokers` and `truth-ledger-v1` are outside the digest today; preimage published at desk `/api/ledger/checkpoint` | REAL, partial coverage |

Every item in the "Today" column is true of the live system and none of it is HSM, MPC or quorum. The design
below makes the stronger statements true, one at a time, each verifiable from outside.

## 2. Outcome (what success looks like)

1. No issuing, anchoring or root action on UnyKorn Chain or the rail depends on one person's key.
2. Every key that signs anything is enrolled, rotated and revoked by a record in the same trail as the
   receipts, readable at proof.unykorn.org and recomputable from chain state.
3. The full receipt trail can be rebuilt by a third party from copies UnyKorn cannot edit, and checked
   against UnyKorn Chain batches and the Base digest, with a tool UnyKorn publishes but does not need to run.
4. The replies to Richard and Hamna (Option A grade) become true line by line, and each line points at the
   artifact that makes it true.

Success criteria are the acceptance tests in §8.

## 3. Approaches considered

- **A. Stream-first (chosen).** Key history and bundle hashes ride on `pallet-anchor` as two new streams,
  `keys` and `bundles`, with no runtime change. Quorum control of Root and writers lands with spec 102.
  Machine keys move into cloud KMS as a hardening step after the control model exists.
- **B. Pallet-first.** A typed `pallet-keys` in spec 102. Cleaner storage, but every step waits on a
  runtime upgrade. Taken as the follow-on to A (§7, phase 5), not the first move.
- **C. KMS-first.** Move all keys into KMS before anything else. Changes where keys live, not who controls
  them or how the history is audited. It is phase 4 inside A, not an answer on its own.

## 4. Architecture

```
                 humans (hardware wallets)                 machines (KMS or short-lived enrolled keys)
                 Kevan · Stephen · ops                     rail issuer · UNY writer · EVM writer · Base checkpoint
                        |  2-of-3                                  |
                        v                                          v
   UnyKorn Chain  Council (spec 101: members) --spec 102--> Root for anchor.set_writer, validator set, setCode
                  Sudo (spec 101: one key) --spec 102--> multisig 2-of-3 --ADR-0004 step D--> removed
                        |
   pallet-anchor streams:  desk . rail . agents . truth-ledger-v1 . KEYS . BUNDLES
                        |
   rail  - signs receipts with the key enrolled for "now" -> /prove/keys (list, windows) -> keys stream
   mirror - nightly bundle (receipts + prove ledger + anchor leaves) -> S3 Object Lock + IPFS pin -> bundles stream
   proof.unykorn.org - reads keys + bundles streams, shows history, links the rebuild tool
   rebuild tool (402-truth repo) - bundles + chain batches + Base tx -> Verified / what was not checked
```

### 4.1 Key authority and roles

| Role | Holder | Signs | Where the key lives |
|---|---|---|---|
| Council member (x3) | Kevan, Stephen, UnyKorn ops | Council proposals and votes; key enrollment attestations | Hardware wallet (Ledger, Polkadot app, sr25519/ed25519). The ops member is a hardware wallet held by the ops lead, not a server key |
| Rail receipt issuer | rail process | payment and prove receipts | 30-day operational Ed25519 key; phase 1 a file on the rail, phase 4 AWS KMS `ECC_NIST_EDWARDS25519` (`ED25519_SHA_512`, `MessageType: RAW`) in the UnyKorn AWS account; the public key is exported once per rotation and enrolled like any other key |
| UNY anchor writer | anchor service | `anchor.anchor` extrinsics | Substrate keystore on the rail now; rotated per 4.3; set via Council from spec 102 |
| EVM anchor writer / registry owner | anchor service | AnchorRegistry v2 `anchor()` | keystore on the rail now; owner moves to a 2-of-3 Safe on the record chain (AR-03), writer stays a rotated hot key |
| Base checkpoint signer | checkpoint service | one daily self-transfer on Base | AWS KMS `ECC_SECG_P256K1` after GATE-11 (root key retired, IAM roles); until then the keystore, enrolled in `keys` so the window is explicit |
| Validators (x8) | UnyKorn ops | blocks and GRANDPA votes | node keystores; session keys rotated with `author_rotateKeys` + `session.setKeys`; membership via `RootOrTwoThirdsCouncil` (already wired for `pallet-validator-set`) |

Rule: humans hold hardware keys, machines hold KMS keys or short-lived enrolled keys. No role holds a
long-lived file key after phase 4.

### 4.2 The `keys` stream

A leaf is the canonical JSON (RFC 8785) of one key event, hashed like every other anchor leaf
(`leafOf` in `anchor/lib.mjs`). Event kinds:

```json
{ "v": 1, "kind": "enroll",  "role": "rail-receipt-issuer", "key_id": "g402-key-<16hex>",
  "alg": "ed25519", "public_key": "<hex>", "valid_from": "<ISO>", "valid_to": "<ISO>",
  "enrolled_by": ["<council-member-ss58>"], "prev_key_id": "g402-key-...|null",
  "sig_prev": "<hex|null>", "sig_new": "<hex>", "sig_council": "<hex>", "at": "<ISO>" }
{ "v": 1, "kind": "revoke",  "role": "...", "key_id": "...", "reason": "rotation|compromise|retired",
  "effective": "<ISO>", "sig_council": "<hex>", "at": "<ISO>" }
```

- `enroll` is signed three ways: by the previous key of that role (`sig_prev`, proves continuity), by the
  new key (`sig_new`, proves possession), and by one Council member's hardware key (`sig_council`, proves
  authority). The first enrollment of a role has `prev_key_id = null` and `sig_prev = null`.
- `revoke` is signed by a Council member only (the compromised key must not be needed to revoke it).
- The rail's `/prove/keys` returns the full list with windows and status, generated from the same events it
  submits to the stream, and `verdict()` accepts a receipt if `signature.key_id` was enrolled and not revoked
  at the receipt's **anchor time**: the finalized block time of the UnyKorn Chain batch whose leaf is this
  receipt (read from the desk/explorer anchor rows). A receipt not yet in a finalized batch (the first anchor
  interval after issue) gets `time_basis: "pending_anchor"`, a signature check only, and never the word
  Verified; the receipt's own `at` is shown but is not the basis of the verdict. The current single-key check
  is removed.
- Payment receipts already carry `signature_key_id` into the `rail` stream (anchor-uny-all.mjs line 83), so the
  join between a receipt batch and the key that signed it is already on chain.
- Writer and checkpoint keys are enrolled the same way (`role` = `uny-anchor-writer`, `evm-anchor-writer`,
  `base-checkpoint`); their on-chain authorization (Council `set_writer`, Safe owner change) is the second,
  native record.
- The `keys` and `bundles` streams are written to **both** chains: UnyKorn Chain by `anchor-uny-all.mjs`
  (the only deployed copy of the anchor helpers is `unykorn-substrate/unykorn/anchor-uny`) and the EVM record
  chain by `anchor/anchor-all.mjs` in this repo, and `checkpoint-base.mjs` digests every stream the registry
  holds (`CHECKPOINT_STREAMS`, default `desk,rail,agents,brokers,keys,bundles`), so the daily Base digest
  covers key history and bundle hashes. Without the EVM side the Base checkpoint would not cover them.
- The key list is not single-origin: the rail serves it at `/prove/keys` and `/.well-known/g402-keys.json`,
  and the explorer mirrors it at `/api/keys`, each read from the on-chain stream where possible.

### 4.3 Rotation protocol (every 30 days or on demand)

1. Generate the new key in its home (phase 1: file on the rail, mode 600; phase 4: KMS key version).
2. Build the `enroll` event; collect `sig_prev` (old key), `sig_new` (new key), `sig_council` (one hardware
   wallet, interactive, Kevan or Stephen or ops).
3. Append the event to the rail's key events log (append-only, same rules as the prove ledger) and publish it
   at `/prove/keys`.
4. The next anchor run picks up new key events into the `keys` stream (batch, finalized within seconds).
5. The rail switches signing to the new key at `valid_from` (default: next run after the enrollment is
   finalized on chain). Old key stays valid until its `valid_to`, which overlaps the new key by 24 hours so
   in-flight receipts verify.
6. Compromise path: a Council member signs `revoke` with `effective` = now; the rail refuses to sign with that
   key; `verdict()` marks receipts signed after `effective` as invalid and receipts before it as valid but
   `revoked_key: true` with the revocation leaf linked.

7. Destruction: once a retired key's `valid_to` has passed, every copy of its private key is destroyed, on the
   host and on the laptop, and the ship receipt records each path removed and the SHA-256 of the public key.
   Destruction is irreversible and happens only on Kevan's go.

The first run of this protocol retires `g402-key-abd1d4075c8eeded` for two reasons: it has signed since
September with no window, and a copy of it lives on the laptop. The rotation plus the destruction of that
laptop copy (and the 21 stray test keys) is itself the proof that rotation works.

### 4.4 Quorum control of UnyKorn Chain

Spec 101 facts: `Council` (pallet-collective) and `pallet-validator-set` are live; `RootOrTwoThirdsCouncil`
exists in `configs_unykorn.rs` but is wired only to the validator set; `anchor.set_writer` is `ensure_root`;
Council membership is set by Root; `pallet_multisig` is not in the runtime; `Sudo.Key` is one account.

Phase 3 (spec 102 runtime upgrade, rehearsed on a local 4-validator network first, as ADR-0004 step B
requires):

- `pallet-anchor::Config::WriterOrigin` = `RootOrTwoThirdsCouncil` (new associated type; `set_writer` uses it).
- Add `pallet_multisig` (Polkadot SDK, boring) so a 2-of-3 account exists on chain.
- The Council is empty today (read 2026-10-26), so `council.setMembers([Kevan, Stephen, ops])` is the first
  sudo action of phase 3 and gets its own go; then `sudo.setKey(multisig_2of3)`. From then on Root requires
  two hardware signatures. After `setKey`, the old sudo secret in the laptop Docker volume is destroyed with a
  recorded public-key hash (same rule as 4.3 step 7).
- `sudo.removeKey` happens at ADR-0004 step D, once Council has a `setCode` path (spec 103, or the SDK's
  `pallet_scheduler` with Council-approved `system.set_code` through `EnsureProportionAtLeast` mapped to Root).
  Until then the multisig is the honest description: "runtime upgrades need two of three signers".

Every one of these extrinsics is chain=ISSUE and needs Kevan's go, recorded first (rules/10 section 5).

### 4.5 Receipt mirror and rebuild

Nightly (00:30 UTC) the rail produces one bundle for the previous UTC day:

```
bundles/YYYY-MM-DD/
  receipts.jsonl        every payment receipt with `at` in the day, whole rows, as /receipts serves them
  prove.jsonl           prove receipts (ledger.jsonl lines) of the day
  key-events.jsonl      key events of the day
  anchors.json          every UNY and EVM batch of the day touching these records: stream, seq, root, prev_root,
                        count, first_ref, last_ref, tx, block, and the leaves with ref ids (from desk /api/ledger)
  checkpoint.json       the day's Base checkpoint: digest, summary preimage, base_tx, base_block
  MANIFEST.json         file names, byte sizes, SHA-256 of each, bundle_sha256 = SHA-256 of the sorted manifest
```

Destinations, both outside the rail host:

- **AWS S3, a dedicated bucket `genesis402-bundles` created with Object Lock enabled, Compliance mode, initial
  default retention 90 days** (lengthened later by F-KC-4; Compliance retention can be extended, never shortened,
  so the first setting is deliberately short): nobody, including the account root, can delete or overwrite
  inside the window. Bundles hold only the public receipt view (what `/receipts` already serves), never a
  personal-data field. Precondition GATE-11 (root access key deleted, Identity Center only). The bucket and
  its IAM user are created by the HSBC/FTH session, which owns the AWS-side pieces; this workstream uploads only.
- **Third-party IPFS pin** (a pinning service under contract, not UnyKorn hardware): the CID of each bundle
  is content-addressed, so the hash and the location are the same thing. Arweave is the alternative if a
  permanent copy is wanted later (founder flag F-KC-3, cost).

The `bundles` stream gets one leaf per bundle: `{ day, bundle_sha256, cid, s3_key, s3_version_id, count_receipts,
count_prove, count_key_events }`. A bundle whose hash is not on chain is not a bundle.

The same night, `ledger.backup()` (SQLite `VACUUM INTO`) writes `ledger-YYYY-MM-DD.sqlite`; it goes to the
Object Lock bucket under a separate `private/` prefix only (no IPFS pin, no `bundles` leaf; its SHA-256 is in
the bundle index line) so the database file itself, not only the exported rows, survives the host.

**Rebuild tool** `g402-rebuild` in `unykorn-control/packages/g402-verify` (published as `@genesis402/verify`;
TypeScript, zero runtime deps beyond node:crypto): input = a folder of bundles, a UnyKorn Chain read endpoint (chain.unykorn.ai/api/uny
or any archive node), a Base RPC. It recomputes every leaf, rebuilds every batch root, compares to
`Anchor.Anchors` on chain, recomputes the daily digest from the record chain summary and compares to the Base
transaction calldata, verifies every receipt signature against the key that was valid at its time per the
`keys` stream, and prints Verified or the exact step that did not check. It never calls the rail.

### 4.6 proof.unykorn.org

New sections: **Keys** (every role, current key, windows, enrollment leaf, revocations) and **Bundles** (per
day: hash, CID, S3 version, on-chain leaf, "download and rebuild" instructions). The verifier page gains a
"signed by a key valid at the time" line that reads the `keys` stream, replacing "current key".

## 5. Data flow (one paid call, end to end)

1. Buyer pays; rail signs the receipt with the key enrolled for now; receipt row carries `signature.key_id`.
2. Within 15 minutes the receipt is a leaf in a `rail` batch on UnyKorn Chain and on the record chain.
3. Within a day the record chain's state digest is on Base.
4. At 00:30 UTC the receipt is in a bundle in S3 Object Lock and on IPFS; the bundle hash is a `bundles` leaf.
5. An auditor with the bundle, the chain and Base, and no access to UnyKorn, runs `g402-rebuild` and gets
   Verified, including which key signed it and that the key was valid then.

## 6. Error handling and failure paths (each is a test in section 8)

- Rail cannot reach its key (file missing, KMS down): receipt is delivered `unsigned_reason`, operator alerted
  (existing behavior); `/prove/keys` no longer auto-generates a key (the `loadIssuer()` generate-on-missing path
  is removed; a missing key is an alert, never a new key).
- Enrollment with a bad `sig_prev`, `sig_new` or `sig_council`: rejected by the rail's key-event validator and
  never published; test asserts the rejection.
- Receipt signed by a revoked key after `effective`: `verdict()` returns `valid: false, reason: key revoked at ...`.
- Receipt signed by a retired key inside its window: `valid: true, key_status: retired`.
- Bundle upload to S3 fails: IPFS pin still happens, the `bundles` leaf is withheld until both destinations
  confirm, and the night is retried; a day with no leaf after 48 hours is an alert.
- `g402-rebuild` with one tampered byte in `receipts.jsonl`: manifest hash mismatch, exit 1, names the file.
- `g402-rebuild` with a receipt whose `key_id` has no enrollment leaf: exit 1, "key not enrolled".
- Council member key lost: remaining two enroll a replacement member (spec 102) and revoke the lost one; the
  `keys` stream carries the revocation.

## 7. Phases and gates

| Phase | Work | Runtime change | Needs Kevan's go for |
|---|---|---|---|
| 0 (day 1) | key-fetch fails closed: `loadIssuer()` throws when the key file is missing instead of generating one; `/prove/keys` returns 503 `issuer_key_missing` in that state; one rail release on its own | none | rail deploy |
| 1 (days 1-5) | `keys` and `bundles` streams in `anchor-uny-all.mjs`; rail key-event log, `/prove/keys` list with windows, time-aware `verdict()`; remove generate-on-missing; first rotation retires the 09-30 key; proof site Keys section | none | first rotation (chain=ISSUE write of a keys batch), rail deploy |
| 2 (days 3-10; deploy after GATE-11) | nightly bundler; dedicated Object Lock bucket (HSBC/FTH session creates it after GATE-11); pinning-service account; `bundles` leaves; `g402-rebuild` tool + README; proof site Bundles section | none | GATE-11 closed, S3 Object Lock (irreversible retention), pinning contract (spend), rail deploy |
| 3 (days 5-14) | spec 102: `WriterOrigin`, `pallet_multisig`; rehearsal on local 4-validator net; `setMembers`, `setKey(multisig)`; writer key rotation via Council | yes (`setCode`) | setCode, setMembers, setKey, each one |
| 4 (after GATE-11) | Base checkpoint key to AWS KMS `ECC_SECG_P256K1`; rail issuer to AWS KMS `ECC_NIST_EDWARDS25519`; UNY anchor writer stays a rotated Substrate key (no KMS sr25519); EVM registry owner to 2-of-3 Safe (AR-03). All in the one UnyKorn AWS account | none | KMS key creation (HSBC/FTH session creates, this workstream is told first), Safe ceremony |
| 5 (later) | `pallet-keys` typed storage replacing the JSON leaves; `sudo.removeKey` (ADR-0004 D) | yes | setCode, removeKey |

Claims allowed at the end of each phase (marketing-copy ADR to follow, ADR-0003 wording updated):

- after 1: "Every signing key is published with its validity window; every rotation is a signed event on the
  same chain as the receipts."
- after 2: "The full receipt trail is copied nightly to storage UnyKorn cannot edit, and anyone can rebuild
  and check it against Base with our open tool."
- after 3: "Changes to UnyKorn Chain's writers and validators need two of three signers."
- after 4: "Machine signing keys live in cloud HSM-backed key services; people hold hardware keys."
- never, until it exists: "MPC", "threshold signing", "decentralized", "censorship-resistant" (ADR-0004).

## 8. Acceptance tests (RED first, each run and shown before the phase is called done)

1. `/prove/keys` returns two or more entries after the first rotation; the 09-30 key has `status: retired` and a `valid_to`.
2. A receipt signed before rotation verifies `valid: true` at `/receipts/{id}/verify` after rotation.
3. A receipt signed by a revoked key after `effective` verifies `valid: false` with the revocation leaf id.
4. An `enroll` event with a wrong `sig_council` is rejected (HTTP 400 on the internal endpoint; unit test).
5. `keys` batch on chain: `Anchor.Anchors(keccak("keys"), seq)` root equals the root recomputed from the
   events in `/prove/keys`.
6. A nightly bundle exists in S3 with `ObjectLockMode=COMPLIANCE`; a delete attempt from the deployer role
   returns AccessDenied; the IPFS CID resolves from a public gateway; the `bundles` leaf matches the manifest.
7. `g402-rebuild` on yesterday's bundle, run from a machine that cannot reach twin.unykorn.org (hosts entry
   to 127.0.0.1), prints Verified; the same run after flipping one byte prints the failing file and exits 1.
8. Spec 102 rehearsal: on the local net, `anchor.set_writer` from a 1-of-3 Council origin fails `BadOrigin`;
   from 2-of-3 succeeds; `sudo.sudo` from the old key fails after `setKey`.
9. HEARTH rule 10 check: every receipt-log and ledger file hash before and after each deploy is recorded in
   the ship receipt; a mismatch stops the phase.

## 9. Founder flags opened by this design

- **F-KC-1** XRPL issuer `rJLMSTy...` (Domain `troptions.org`, live IOU obligations named USDC/USDT/EURC/DAI) and
  the Polygon admin `0x8aced...` (EIP-7702 delegation, marked compromised): out of scope here; needs its own
  decision (retire or harden). Nothing in this design references them.
- **F-KC-2** Who is the third Council member (ops) and which hardware wallet model; Stephen's consent.
- **F-KC-3** Pinning service choice and spend; Arweave yes/no.
- **F-KC-4** S3 Object Lock retention: 90 days at creation, lengthened later (Compliance retention only ever grows).
- **F-KC-5** GATE-11 (root access key deleted, Identity Center only) must close before any AWS resource in this
  design is created; the HSBC/FTH session creates them and is told first.
- **F-KC-6** RESOLVED 2026-10-26: Kevan confirmed the all-AWS decision in this thread (section 0).
- **F-KC-7** Issuance pilots outside this spec (per the HSBC/FTH live inventory 2026-10-26): the USDF mainnet
  issuer is one master key with thresholds 0/0/0 and supply 0, its hardening runbook unexecuted; no mainnet
  mint-record rule exists. Rule to adopt in the issuance spec: no mainnet mint without an attestation id in
  the memo and a RECORDS line, enforced in the console that builds the transaction. Public replies must not
  say role-based mint and burn exist today.
- **F-KC-8** Destroy the laptop copy of `g402-key-abd1d4075c8eeded` and the 21 stray test keys after the first
  rotation's `valid_to` (4.3 step 7); irreversible, Kevan's go, paths and public-key hashes in the ship receipt.

## 10. Dependencies and sources

- `dev/blockchain/unykorn-substrate/unykorn/pallets/anchor/src/lib.rs` (set_writer ensure_root), `unykorn/runtime/configs_unykorn.rs`
  (RootOrTwoThirdsCouncil), ADR-0004, ADR-0006 (this repo), `GitHub_Audit/UnyKorn-X402-aws/packages/fth-x402-site/_ops_prove.cjs`,
  `_ops_receipt_sign.cjs`, `_ops_ledger.cjs`, `docs/decisions/ADR-0003`, war-room `deploys/2026-10-25/anchor-uny-all.mjs`,
  `besu-node1/unykorn-checkpoint.service`, `anchor/checkpoint-base.mjs` and `anchor/anchor-all.mjs` (this repo),
  `unykorn-control/packages/g402-verify`, and the live-inventory review
  `war-room/orchestrator/dispatch/REVIEW-KEY-CUSTODY-SPEC-vs-LIVE-2026-10-26.md` (HSBC/FTH session).
- Primary canon (ANVIL): NIST SP 800-57 (key hierarchy, rotation), RFC 6962 (leaf hashing already used),
  RFC 8785 (JCS, already used), Saltzer & Schroeder (least privilege: machines never hold human authority),
  Amazon one-way doors (every chain write is gated).
