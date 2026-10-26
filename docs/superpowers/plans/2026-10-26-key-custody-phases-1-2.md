# Key Custody and Record Rebuild, Phases 1 and 2 — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Put every signing key's history on UnyKorn Chain with a working rotation, and give any third party a nightly copy of the receipt trail they can rebuild and check against the chain and Base without asking UnyKorn.

**Architecture:** Two new `pallet-anchor` streams, `keys` and `bundles`, are fed by the existing 15-minute anchor job on the rail host. The rail gains an append-only key-event log, a time-aware verifier and admin endpoints that produce a three-signature enrollment (old key, new key, offline authority). A nightly bundler packs the day's receipts into a deterministic tarball, ships it to S3 Object Lock and an IPFS pinning service, and records its hash. A new `g402-rebuild` command in `@genesis402/verify` rebuilds and checks a bundle offline.

**Tech Stack:** Node 22+ CommonJS on the rail (`node:test`, `node:crypto`, `node:sqlite`), ES modules for the anchor job (`@polkadot/api 17.0.1`), Cloudflare Workers + D1 for desk and explorer, TypeScript (type-stripped, zero deps) for `@genesis402/verify`, `@aws-sdk/client-s3` pinned exact, Pinata HTTP API via `fetch`, systemd timers.

**Spec:** `docs/superpowers/specs/2026-10-26-key-custody-and-record-rebuild-design.md` (this repo). Sections 4.2, 4.3, 4.5, 4.6, 6, 7 (phases 1 and 2) and 8 (tests 1 to 7, 9).

## Repositories touched

| Repo (local path) | Role in this plan | Test command |
|---|---|---|
| `C:\Users\Kevan\GitHub_Audit\UnyKorn-X402-aws` (rail), package `packages/fth-x402-site` | key events, verifier, admin routes, bundler, uploaders, `/bundles` | `node --test <file>_test.cjs` per module (repo convention) |
| `C:\Users\Kevan\dev\blockchain\unykorn-substrate`, dir `unykorn/anchor-uny` | `keysStream`, `bundlesStream` in `anchor-uny-all.mjs` | `npm test` (node --test "test/*.test.mjs") |
| `C:\Users\Kevan\dev\platforms\unykorn-desk` | accept streams `uny:keys`, `uny:bundles` | `npm test` |
| `C:\Users\Kevan\dev\platforms\unykorn-chain-explorer` | `/api/anchors`, `/api/keys`, `/api/bundles`, page sections, verifier line | `npm test` |
| `C:\Users\Kevan\unykorn-control`, package `packages/g402-verify` | `g402-rebuild` | `npm test` (node --test test/*.test.ts) |
| this repo | plan, ship receipts, ADR pointer | none |

Each repo gets its own branch `feat/key-custody-p1` (phase 1) and `feat/key-custody-p2` (phase 2). Nothing is deployed from a task; deploys are Tasks 9 and 17 only.

## Global Constraints

- FORGE-CLASS for every task: `entity=UnyKorn LLC sec=CRITICAL claims=MARKETING custody=NONE hearth=TOUCHES chain=ISSUE surface=PUBLIC`. Each task carries a one-paragraph brief `.forge/task-kc<N>-brief.md` in its repo and a report after; `sec=CRITICAL` means two independent reviewers (one is the `failure-path-reviewer` agent) before merge.
- Never log, print, echo or commit a private key, seed, keystore JSON or password file. Tests generate keys in memory or in a temp dir.
- Configuration in the environment only (systemd drop-ins root-only on the rail, Worker secrets for Cloudflare). No new config constants in code.
- New dependency allowed in this plan: exactly one, `@aws-sdk/client-s3`, pinned to an exact version at least two weeks old at install time, in the rail package. Everything else uses `node:` builtins or `fetch`.
- Canonical JSON is RFC 8785 (JCS) via the existing `canonicalize()` in `_ops_receipt_sign.cjs`; anchor leaves use `leafOf(type,row) = sha256("unykorn-leaf-v1:" + type + ":" + canonical(row))` from `anchor-uny/lib.mjs`. Do not add a third canonicalizer.
- Key validity is a half-open window judged at the receipt's **anchor time** `T` (the `at` of the finalized UnyKorn Chain batch whose leaf is the receipt): valid when `valid_from <= T < valid_to`, and `revoke.effective <= T` makes it invalid regardless of the window. A receipt with no finalized batch yet is `time_basis: 'pending_anchor'`: signature checked, validity provisional, never "Verified". The receipt's own `at` is never the basis of a verdict (spec decision log, tightening point 2).
- Cloud: one AWS account only. No AWS resource (bucket, IAM user, KMS key) is created by this workstream; the HSBC/FTH session creates them after GATE-11 closes and is told before, in writing, what is needed (name, policy, region). Tasks that need a resource stop at that hand-off.
- Work happens in the per-repo worktrees named in the ledger (`.superpowers/sdd/2026-10-26-key-custody-phases-1-2/progress.md`). The rail worktree is based on branch `rail-stellar-1` (d7bf9b0), the branch the live release 1025a-stellar was staged from; `main` is not the live code. The only deployed copy of the UNY anchor helpers is `unykorn-substrate/unykorn/anchor-uny`; copies under other repos are stale and must not be edited.
- Rail test conventions: unit tests are `node --test <file>_test.cjs`; the `*_http_test.cjs` files are PASS/FAIL scripts that start the real server on a random port and need `npm ci --ignore-scripts` in the worktree first. Node 24 locally; the rail runs Node 22, so use nothing newer than Node 22 APIs.
- Nothing is posted publicly from any task. The two LinkedIn replies wait for Tasks 9 and 17 to be live and then go through `~/.claude/rules/11-public-posting-gate.md` (check file in `war-room/outbox/posts/`, forbidden-strings grep, sha256, Kevan posts).
- Key ids keep the existing form `g402-key-` + first 16 hex of SHA-256 of the SPKI DER of the public key.
- Forbidden words anywhere in served copy or code comments that render: "HSM", "MPC", "threshold", "tamper-proof", "immutable", "anchored" (ADR-0003), "decentralized", "censorship-resistant" (ADR-0004), any retired entity name. Allowed phase-1 and phase-2 sentences are spec section 7, verbatim.
- Receipt logs, `ledger.jsonl`, `key-events.jsonl` and `ledger.sqlite` are append-only and never rewritten (HEARTH rule 3). Every deploy records their SHA-256 before and after in the ship receipt (HEARTH rule 10, spec test 9).
- Every on-chain write and every rail deploy waits for Kevan's recorded go (rules/10 section 5). Tasks 9 and 17 are the only tasks that touch live systems.

## Review Focus

Inputs the spec implies but no task's tests exercised at first pass. Each line now has its test in the task named.

1. A receipt whose `at` equals a key's `valid_to` exactly must verify invalid under that key (half-open window). Test added in Task 4.
2. Two `enroll` events for the same `key_id` (the same public key enrolled twice) must be rejected; otherwise a replay could extend a window. Test added in Task 2.
3. `GET /prove/keys/events?from=N` with more than 500 events must page contiguously with no gap or duplicate, since the anchor job refuses non-contiguous sequences. Test added in Task 5.
4. A UTC day with zero receipts must still produce a bundle (empty `receipts.jsonl`, a manifest, a leaf), or the auditor cannot tell "no receipts" from "missing day". Test added in Task 10.
5. Running the nightly bundler twice for the same day must not create a second leaf or a second upload; the bundle hash is the idempotency key. Test added in Task 13.

---

## Phase 0 — key fetch fails closed (ships alone, first)

### Task 0: `loadIssuer` never generates a key; `/prove/keys` fails closed

**Files:**
- Modify: `packages/fth-x402-site/_ops_prove.cjs:40-53` (`loadIssuer`)
- Modify: `packages/fth-x402-site/task-server.js:1470` (`/prove/keys`), `:1748` (`/prove/stats`)
- Test: `packages/fth-x402-site/_ops_prove_failclosed_test.cjs`

**Interfaces:**
- Produces: `loadIssuer()` throws `Error('issuer_key_missing')` when `issuer.key.pem` is absent and writes nothing. `GET /prove/keys` and `GET /prove/stats` answer `503 { error: 'issuer_key_missing' }` in that state, and the guardian gets a `crit` alert `issuer_key_missing` (reuse the alert path `signInPlace` already triggers). Everything else unchanged; this is the whole phase 0 release.

- [ ] **Step 0: Read-only chain facts for the ledger** — Run through `https://chain.unykorn.ai/api/uny` (JSON-RPC `state_getStorage`): `Council.Members` (key `0xaebd463ed9925c488c112434d61debc0ba7fb8745735dc3be2a2c61a72c39e78`) and `Sudo.Key` (key `0x5c0d1176a568c1f92944340dbfed9e9c530ebca703c85910e7164cb7d1c9e47b`). Expected today: Members `null` (empty), Sudo.Key one 32-byte account. Paste both results into the report file; they go into the ship receipt and the spec's Today table.

- [ ] **Step 1: Write the failing tests**

```js
test('loadIssuer throws when the key file is missing and creates no file', () => { process.env.PROVE_DIR = tmp; assert.throws(() => P.loadIssuer(), /issuer_key_missing/); assert.deepEqual(fs.readdirSync(tmp), []); });
test('registryEntry does not mint a key either', () => { assert.throws(() => P.registryEntry(), /issuer_key_missing/); assert.deepEqual(fs.readdirSync(tmp), []); });
test('loadIssuer still loads an existing key', () => { writeKey(tmp); assert.match(P.loadIssuer().keyId, /^g402-key-[0-9a-f]{16}$/); });
test('/prove/keys is 503 issuer_key_missing without a key', async () => { /* request helper from _ops_credits_http_test.cjs; assert status 503, body.error */ });
```

- [ ] **Step 2: Run to verify fail** — `node --test packages/fth-x402-site/_ops_prove_failclosed_test.cjs` → FAIL (a key file appears; route answers 200).
- [ ] **Step 3: Implement** — delete the `else { generateKeyPairSync … writeFileSync }` branch; wrap the two routes in a try/catch that maps `issuer_key_missing` to 503.
- [ ] **Step 4: Run to verify pass** — the new file plus `_ops_receipt_sign_test.cjs` → PASS.
- [ ] **Step 5: Commit** — `git commit -am "rail: issuer key fetch fails closed (no key is ever generated at runtime); /prove/keys 503 when missing"`
- [ ] **Step 6: Release `1026a-0` on Kevan's go** — stage dir, backup first, hashes before/after (`issuer.key.pem` hash unchanged), verify served `GET /prove/keys` still 200 with the live key. Ship receipt `.forge/ship-receipt-1026a-0-failclosed.md` in this repo.

## Phase 1 — key history on chain, first rotation

### Task 1: Bring the local anchor job up to the deployed copy

**Files:**
- Modify: `unykorn-substrate/unykorn/anchor-uny/anchor-uny-all.mjs` (replace with the deployed copy)
- Reference: `C:\UnyKorn-Sync\war-room\deploys\2026-10-25\anchor-uny-all.mjs` (sha256 `14c83c3142970e35221ecb1b5399c8126bb2f2f703c6a047ec6ab89212977249`, the file running on the rail since 2026-10-25)

**Interfaces:**
- Produces: a local `anchor-uny-all.mjs` identical to production, with `truthStream()` and the `--dry` flag, so Tasks 7 and 14 extend the real file.

- [ ] **Step 1: Confirm the local copy is stale**

Run: `grep -c truthStream unykorn/anchor-uny/anchor-uny-all.mjs`
Expected: `0`

- [ ] **Step 2: Copy the deployed file over the local one and check its hash**

Run: `cp "/c/UnyKorn-Sync/war-room/deploys/2026-10-25/anchor-uny-all.mjs" unykorn/anchor-uny/anchor-uny-all.mjs && sha256sum unykorn/anchor-uny/anchor-uny-all.mjs`
Expected: `14c83c3142970e35221ecb1b5399c8126bb2f2f703c6a047ec6ab89212977249`

- [ ] **Step 3: Run the existing unit tests**

Run: `cd unykorn/anchor-uny && npm run test:unit`
Expected: all pass (merkle parity tests).

- [ ] **Step 4: Fix the two docs that contradict the live state** — `unykorn/anchor-uny/README.md` line "Status: **LOCAL/DEMO** … No production job calls this yet" becomes "Status: **REAL**. Runs on the Oracle host as `unykorn-anchor-uny.service` every 15 minutes (desk, rail, agents, truth-ledger-v1 streams) since 2026-10-10; the EVM record chain job runs in parallel." Find the second with `grep -rn "local rehearsal only" docs unykorn --include=*.md` (the validator-set upgrade doc) and change that sentence to say spec 101 is live on UnyKorn Chain Beta since 2026-10-10 with 8 validators. No other doc edits.

- [ ] **Step 5: Commit**

```bash
git add unykorn/anchor-uny/anchor-uny-all.mjs unykorn/anchor-uny/README.md <the validator-set doc>
git commit -m "anchor-uny: sync anchor-uny-all.mjs with the deployed 2026-10-25 copy (truth-ledger-v1 stream, --dry); docs say what is live"
```

### Task 2: Key-event log and validation module

**Files:**
- Create: `packages/fth-x402-site/_ops_keys.cjs`
- Test: `packages/fth-x402-site/_ops_keys_test.cjs`

**Interfaces:**
- Consumes: `canonicalize(v)` from `_ops_receipt_sign.cjs`.
- Produces (module exports):
  - `DOMAIN_KEYS = 'genesis402-key-event/1'`
  - `keyIdOf(publicKeyPem: string): string`
  - `eventBody(e: object): Buffer` — UTF-8 of `DOMAIN_KEYS + "\n" + canonicalize(e without sig_prev, sig_new, sig_council)`
  - `validateEnroll(e, { prevKey: {publicKeyHex}|null, authorities: string[] }): { ok: boolean, reason?: string }`
  - `validateRevoke(e, { authorities: string[] }): { ok, reason? }`
  - `append(e): { seq: number }` — appends to `KEY_EVENTS` (`path.join(PROVE_DIR, 'key-events.jsonl')`), assigns `e.seq` = previous seq + 1 starting at 1
  - `events(from = 0, limit = 500): { from, limit, total, events: object[] }`
  - `list(now = new Date()): KeyEntry[]` where `KeyEntry = { keyId, alg:'ed25519', issuer:'genesis402-rail', role, publicKeyPem, publicKeyHex, valid_from, valid_to, status: 'active'|'retired'|'revoked'|'pending', enrolled_seq, revoked_seq: number|null, revoked_effective: string|null }`
  - `validAt(keyId: string, atIso: string): { valid: boolean, status: string, reason?: string }`
  - `currentIssuer(role = 'rail-receipt-issuer', now = new Date()): KeyEntry|null` — the active key whose window contains `now`; when two overlap, the one with the later `valid_from`.
  - `authorities(): string[]` — hex Ed25519 public keys from env `KEY_AUTHORITIES` (comma-separated, 64 hex each); empty list means `validateEnroll` fails with `reason: 'no_authorities_configured'`.
- Event shapes are spec section 4.2 verbatim; `sig_*` are 128-hex Ed25519 signatures over `eventBody(e)`. `enrolled_by` holds the hex public key(s) that produced `sig_council` (spec calls them Council members; in phase 1 they are the configured authorities).

- [ ] **Step 1: Write the failing tests**

```js
// _ops_keys_test.cjs — node --test
test('keyIdOf matches the prove module form', () => { assert.match(K.keyIdOf(pem), /^g402-key-[0-9a-f]{16}$/); });
test('first enrollment needs no prev signature but needs an authority signature', () => {
  const e = enroll({ prev: null, newKey: k1, authority: A });
  assert.deepEqual(K.validateEnroll(e, { prevKey: null, authorities: [A.pubHex] }), { ok: true });
});
test('enrollment with a wrong authority signature is rejected', () => {
  const e = enroll({ prev: null, newKey: k1, authority: B });
  assert.equal(K.validateEnroll(e, { prevKey: null, authorities: [A.pubHex] }).reason, 'bad_sig_council');
});
test('rotation needs the previous key signature', () => {
  const e = enroll({ prev: k1, newKey: k2, authority: A }); e.sig_prev = 'ab'.repeat(64);
  assert.equal(K.validateEnroll(e, { prevKey: { publicKeyHex: k1.pubHex }, authorities: [A.pubHex] }).reason, 'bad_sig_prev');
});
test('the same key_id cannot be enrolled twice', () => {
  K.append(enroll({ prev: null, newKey: k1, authority: A }));
  assert.equal(K.validateEnroll(enroll({ prev: k1, newKey: k1, authority: A }), { prevKey: { publicKeyHex: k1.pubHex }, authorities: [A.pubHex] }).reason, 'duplicate_key_id');
});
test('validAt is half-open and revocation wins', () => {
  // k1 valid_from 2026-11-01T00:00:00Z valid_to 2026-12-01T00:00:00Z
  assert.equal(K.validAt(k1.id, '2026-11-01T00:00:00.000Z').valid, true);
  assert.equal(K.validAt(k1.id, '2026-12-01T00:00:00.000Z').valid, false);
  K.append(revoke({ keyId: k1.id, effective: '2026-11-15T00:00:00.000Z', authority: A }));
  assert.deepEqual(K.validAt(k1.id, '2026-11-20T00:00:00.000Z'), { valid: false, status: 'revoked', reason: 'key revoked at 2026-11-15T00:00:00.000Z' });
  assert.equal(K.validAt(k1.id, '2026-11-10T00:00:00.000Z').valid, true);
});
test('events pages contiguously past 500', () => {
  for (let i = 0; i < 1203; i++) K.append(enroll({ prev: null, newKey: fresh(), authority: A }));
  const a = K.events(0, 500), b = K.events(500, 500), c = K.events(1000, 500);
  assert.equal(a.total, 1203); assert.equal(c.events.length, 203);
  assert.deepEqual([...a.events, ...b.events, ...c.events].map((e) => e.seq), Array.from({ length: 1203 }, (_, i) => i + 1));
});
test('currentIssuer picks the later valid_from when windows overlap', () => { /* k1 and k2 overlap 24h; expect k2 */ });
test('no authorities configured fails closed', () => { delete process.env.KEY_AUTHORITIES; assert.equal(K.validateEnroll(e, { prevKey: null, authorities: K.authorities() }).reason, 'no_authorities_configured'); });
```

Tests set `process.env.PROVE_DIR` to a fresh temp dir per test (the prove module already honors `PROVE_DIR`).

- [ ] **Step 2: Run tests to verify they fail**

Run: `node --test packages/fth-x402-site/_ops_keys_test.cjs`
Expected: FAIL, `Cannot find module './_ops_keys.cjs'`

- [ ] **Step 3: Implement `_ops_keys.cjs` with the exports above**

Signatures over `eventBody(e)` with `crypto.sign(null, …)` / `crypto.verify(null, …)`; public keys accepted as 64-hex raw or PEM, converted with the same SPKI prefix trick used in `_ops_receipt_sign.cjs` line 60. `append` holds the file open with `fs.appendFileSync` and re-reads the tail for `seq`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `node --test packages/fth-x402-site/_ops_keys_test.cjs`
Expected: PASS, 9 tests.

- [ ] **Step 5: Commit**

```bash
git add packages/fth-x402-site/_ops_keys.cjs packages/fth-x402-site/_ops_keys_test.cjs
git commit -m "rail: key-event log (enroll/revoke, three signatures, half-open windows, paged events)"
```

### Task 3: Prove module reads the current key from the log and never mints one

**Files:**
- Modify: `packages/fth-x402-site/_ops_prove.cjs:39-54` (`loadIssuer`, `registryEntry`), `:134` (`keyFileExists`)
- Test: `packages/fth-x402-site/_ops_prove_keys_test.cjs` (new)

**Interfaces:**
- Consumes: `currentIssuer`, `list` from Task 2.
- Produces:
  - `loadIssuer(): { priv, keyId, publicKeyPem, publicKeyHex, createdAt }` — reads the private key file for `currentIssuer().keyId` at `path.join(PROVE_DIR, 'keys', keyId + '.pem')`; throws `Error('issuer_key_missing')` when the log has no current key or the file is absent. **The generate-on-missing branch is deleted.**
  - `registryEntry(): KeyEntry` — the current key entry (shape from Task 2) for callers that still want one entry.
  - `registry(): KeyEntry[]` — `keys.list()`.
  - `keyFileExists(): boolean` — true when the current key's PEM exists.
- Backward compatibility: a legacy `issuer.key.pem` with no key-event log is treated as the bootstrap key: on first run, if `key-events.jsonl` is absent and `issuer.key.pem` exists, `_ops_keys.bootstrapLegacy()` writes a synthetic `enroll` (role `rail-receipt-issuer`, `valid_from` = file birthtime, `valid_to` = `valid_from` + 90 days, `sig_prev: null`, `sig_new` by the key, `sig_council: null`, `kind: 'bootstrap'`) so every receipt since 2026-09-30 keeps a valid window. `validateEnroll` accepts `kind: 'bootstrap'` only when the log is empty.

- [ ] **Step 1: Write the failing tests**

```js
test('loadIssuer throws instead of generating when no key exists', () => { assert.throws(() => P.loadIssuer(), /issuer_key_missing/); assert.equal(fs.existsSync(path.join(dir, 'issuer.key.pem')), false); });
test('legacy issuer.key.pem is bootstrapped into the log once', () => { writeLegacyKey(dir); P.loadIssuer(); const ev = K.events(0, 10); assert.equal(ev.total, 1); assert.equal(ev.events[0].kind, 'bootstrap'); P.loadIssuer(); assert.equal(K.events(0, 10).total, 1); });
test('registry lists every key, registryEntry is the current one', () => { /* bootstrap + one rotation; expect 2 entries, registryEntry().keyId == k2 */ });
test('after a revoke of the current key, loadIssuer throws issuer_key_missing', () => { /* revoke k2 effective now; assert.throws */ });
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `node --test packages/fth-x402-site/_ops_prove_keys_test.cjs`
Expected: FAIL (first test: a key file appears; `registry` is not a function).

- [ ] **Step 3: Implement the changes in `_ops_prove.cjs`**

Keep `prove()`, `get()`, `recent()`, `stats()`, `head()` unchanged. Add `registry` to `module.exports`.

- [ ] **Step 4: Run the new and existing prove tests**

Run: `node --test packages/fth-x402-site/_ops_prove_keys_test.cjs packages/fth-x402-site/_ops_receipt_sign_test.cjs`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add packages/fth-x402-site/_ops_prove.cjs packages/fth-x402-site/_ops_prove_keys_test.cjs packages/fth-x402-site/_ops_keys.cjs packages/fth-x402-site/_ops_keys_test.cjs
git commit -m "rail: issuer key comes from the key-event log; a missing key is an error, never a new key; legacy key bootstrapped once"
```

### Task 4: Time-aware receipt verdict

**Files:**
- Modify: `packages/fth-x402-site/_ops_receipt_sign.cjs:71-79` (`verdict`)
- Test: `packages/fth-x402-site/_ops_receipt_sign_test.cjs` (extend)

**Interfaces:**
- Consumes: `KeyEntry[]` and `validAt` semantics from Task 2.
- Produces: `verdict(receipt, keys: KeyEntry[] | KeyEntry, receiptId?: string, validAt?: (keyId, atIso) => {valid,status,reason}, anchoredAt?: string | null) → { receipt_id, signed, valid, reason, key_id, key_status, time_basis: 'anchor' | 'pending_anchor', anchored_at: string | null, keys:'/prove/keys', method, signing_since, limitation }`. A single `KeyEntry` argument (old callers) is wrapped into a one-element list. Lookup is by `signature.key_id`; unknown id → `valid:false, reason:'signed by key <id>, which was never enrolled; see /prove/keys'`. The signature is checked against that key's `publicKeyHex`; then, when `anchoredAt` is a string, `validAt(key_id, anchoredAt)` decides `valid` and `key_status` with `time_basis:'anchor'`; when `anchoredAt` is `null`, `valid` is the signature result alone, `key_status:'provisional'`, `time_basis:'pending_anchor'`, and `reason` ends with `'; not yet in a finalized batch, re-check after the next anchor run'`.
- The `limitation` string becomes exactly: `"A signature shows the receipt was issued by a key this rail had enrolled at the time and has not been changed since. It is not an external timestamp or a third-party attestation."`

- [ ] **Step 1: Write the failing tests**

```js
test('receipt anchored inside a retired key window is valid with key_status retired', () => { const v = S.verdict(rOld, [kOldEntry, kNewEntry], rOld.receipt_id, validAt, '2026-11-20T00:05:00.000Z'); assert.equal(v.valid, true); assert.equal(v.key_status, 'retired'); assert.equal(v.time_basis, 'anchor'); });
test('receipt anchored exactly at valid_to is invalid (half-open)', () => { assert.equal(S.verdict(rOld, entries, null, validAt, '2026-12-01T00:00:00.000Z').valid, false); });
test('the receipt timestamp is ignored: at inside the window but anchored after valid_to is invalid', () => { const r = signedAt(kOld, '2026-11-30T23:59:00.000Z'); assert.equal(S.verdict(r, entries, null, validAt, '2026-12-01T00:10:00.000Z').valid, false); });
test('receipt anchored after a revocation is invalid and names the revocation', () => { const v = S.verdict(rAfter, entries, null, validAt, '2026-11-16T00:00:00.000Z'); assert.equal(v.valid, false); assert.match(v.reason, /key revoked at 2026-11-15/); });
test('receipt with no finalized batch yet is pending_anchor and provisional', () => { const v = S.verdict(rNew, entries, null, validAt, null); assert.equal(v.time_basis, 'pending_anchor'); assert.equal(v.key_status, 'provisional'); assert.match(v.reason, /re-check after the next anchor run/); });
test('receipt signed by an unknown key id is invalid', () => { assert.match(S.verdict(rUnknown, entries, null, validAt, t).reason, /never enrolled/); });
test('old single-entry call still works', () => { assert.equal(S.verdict(rNew, kNewEntry, null, validAt, t).valid, true); });
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `node --test packages/fth-x402-site/_ops_receipt_sign_test.cjs`
Expected: FAIL on the four new tests (current `verdict` rejects any non-current key).

- [ ] **Step 3: Implement the new `verdict`**

Remove the line-74 current-key check; add the lookup and `validAt` call. `verify()` is unchanged.

- [ ] **Step 4: Run tests to verify they pass**

Run: `node --test packages/fth-x402-site/_ops_receipt_sign_test.cjs`
Expected: PASS, all tests including the pre-existing ones.

- [ ] **Step 5: Commit**

```bash
git add packages/fth-x402-site/_ops_receipt_sign.cjs packages/fth-x402-site/_ops_receipt_sign_test.cjs
git commit -m "rail: verdict accepts any key that was enrolled and unrevoked at receipt time (half-open windows)"
```

### Task 5: Rail routes — public key list and events, admin propose/commit/revoke

**Files:**
- Modify: `packages/fth-x402-site/task-server.js:1470` (`/prove/keys`), `:1708-1742` (verify routes pass `prove.registry()` and `keys.validAt`), `:1748` (`/prove/stats` keyId → `registryEntry().keyId` unchanged), free-endpoint lists at `:1144` and `:1461` (add `/prove/keys/events`)
- Create: `packages/fth-x402-site/_ops_keys_admin.cjs`
- Test: `packages/fth-x402-site/_ops_keys_http_test.cjs`

**Interfaces:**
- Consumes: Task 2 (`events`, `list`, `validateEnroll`, `validateRevoke`, `append`, `authorities`, `eventBody`), Task 3 (`registry`, `loadIssuer`), Task 4 (`verdict`).
- Produces (HTTP):
  - `GET /prove/keys` → `KeyEntry[]` (all keys, newest first). Backward compatible: the first element is the current key, so existing clients reading `[0]` keep working. `GET /.well-known/g402-keys.json` returns the same body (second origin path for the key list; free endpoint).
  - `GET /prove/keys/events?from=N&limit=M` → `{ from, limit, total, events }`, limit capped at 500. Free endpoint.
  - `POST /admin/keys/propose` body `{ role, valid_from?, valid_to? }` → generates a new Ed25519 key into `PROVE_DIR/keys/<keyId>.pem` (mode 600, status `pending`, not yet enrolled), returns `{ event: <enroll without sig_council>, body_hex: eventBody(event).toString('hex') }` with `sig_prev` and `sig_new` already filled. Default window: `valid_from` = now + 15 minutes, `valid_to` = `valid_from` + 30 days.
  - `POST /admin/keys/commit` body `{ key_id, sig_council, enrolled_by }` → validates with `validateEnroll` against `authorities()`, appends, returns `{ seq, keyId }`. Returns 400 with the `reason` on failure and deletes nothing.
  - `POST /admin/keys/revoke` body `{ key_id, effective, reason, sig_council, enrolled_by }` → `validateRevoke`, append, return `{ seq }`.
  - Admin routes require header `x-admin-key` equal to env `KEYS_ADMIN_KEY` (same pattern as the owed-admin routes: value in a root-only systemd drop-in, never printed); missing or wrong → 401 with body `{ error: 'unauthorized' }` and no side effect.
- `_ops_keys_admin.cjs` exports `propose(body)`, `commit(body)`, `revoke(body)` returning `{ status, body }` so the HTTP test can call them without a socket; `task-server.js` only maps routes.
- Create `packages/fth-x402-site/_ops_anchor_lookup.cjs` exporting `anchoredAt(receiptId, { fetch = globalThis.fetch, origin = process.env.PROOF_ORIGIN || 'https://proof.unykorn.org', timeoutMs = 4000 } = {}): Promise<string | null>` — `GET <origin>/api/verify?ref=<receiptId>`; returns the `at` of the record whose batch stream is `uny:rail` (UnyKorn Chain), else of `rail` (record chain), else `null` when `found:false`, on any error, or on timeout (a lookup failure degrades to `pending_anchor`, never to a false "valid"). The three verify routes call it and pass the result as `anchoredAt` to `verdict`. Test: injected `fetch` returning a fixture with both streams → `uny:rail` time chosen; `found:false` → `null`; a thrown fetch → `null`.

- [ ] **Step 1: Write the failing tests**

```js
test('GET /prove/keys returns the full list with the current key first', async () => { /* two keys; assert body.length === 2 && body[0].status === 'active' */ });
test('GET /prove/keys/events pages contiguously past 500', async () => { /* 1203 events; from=0,500,1000 → seqs 1..1203 with no gap */ });
test('propose then commit with a valid authority signature enrolls the key', async () => { const p = await A.propose({ role: 'rail-receipt-issuer' }); const sig = signHex(authority, Buffer.from(p.body.body_hex, 'hex')); const c = await A.commit({ key_id: p.body.event.key_id, sig_council: sig, enrolled_by: [authority.pubHex] }); assert.equal(c.status, 200); assert.equal(K.list().length, 2); });
test('commit with a bad authority signature is 400 bad_sig_council and enrolls nothing', async () => { /* assert status 400, reason, K.list().length unchanged */ });
test('admin routes without x-admin-key are 401 and append nothing', async () => { /* via task-server request helper used by _ops_credits_http_test.cjs */ });
test('revoke by authority makes validAt false after effective', async () => { /* assert K.validAt(k.id, after).valid === false */ });
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `node --test packages/fth-x402-site/_ops_keys_http_test.cjs`
Expected: FAIL, module not found.

- [ ] **Step 3: Implement `_ops_keys_admin.cjs` and wire the routes in `task-server.js`**

Verify routes change from `receiptSign.verdict(r, prove.registryEntry(), id)` to `receiptSign.verdict(r, prove.registry(), id, keys.validAt)` at lines 1713, 1721, 1742.

- [ ] **Step 4: Run the new tests plus the existing HTTP tests that touch verify**

Run: `node --test packages/fth-x402-site/_ops_keys_http_test.cjs packages/fth-x402-site/_ops_receipts_paging_test.cjs packages/fth-x402-site/_ops_receipt_sign_test.cjs`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add packages/fth-x402-site/task-server.js packages/fth-x402-site/_ops_keys_admin.cjs packages/fth-x402-site/_ops_keys_http_test.cjs
git commit -m "rail: /prove/keys lists every key with windows; /prove/keys/events paged; admin propose/commit/revoke behind KEYS_ADMIN_KEY"
```

### Task 6: Offline authority signing tool

**Files:**
- Create: `packages/fth-x402-site/tools/key-authority-sign.mjs`
- Create: `packages/fth-x402-site/tools/key-authority-new.mjs`
- Test: `packages/fth-x402-site/tools/key-authority_test.mjs`

**Interfaces:**
- Consumes: `body_hex` from Task 5 `propose`.
- Produces:
  - `key-authority-new.mjs --out <file.json>` → writes an Ed25519 keystore `{ v:1, alg:'ed25519', public_key_hex, cipher:'aes-256-gcm', kdf:'scrypt', salt, iv, tag, ciphertext }` encrypted with a passphrase read from the terminal (never from argv or env), prints only `public_key_hex`.
  - `key-authority-sign.mjs --keystore <file.json> --body-hex <hex>` → prompts for the passphrase, prints `{ "sig_council": "<128hex>", "enrolled_by": ["<pubhex>"] }` and nothing else.
  - Exported for tests: `signBody(keystoreJson, passphrase, bodyHex): { sig_council, enrolled_by }` and `newKeystore(passphrase): { json, public_key_hex }`.
- The keystore is Kevan's phase-1 authority (spec F-KC-2 decides the hardware model later). It is created and used on the laptop or an offline machine only; nothing in this task runs on the rail.

- [ ] **Step 1: Write the failing tests**

```js
test('a signature from the tool verifies with node:crypto against the published public key', () => { const { json, public_key_hex } = T.newKeystore('pw'); const out = T.signBody(json, 'pw', body.toString('hex')); assert.equal(verifyHex(public_key_hex, body, out.sig_council), true); assert.deepEqual(out.enrolled_by, [public_key_hex]); });
test('wrong passphrase throws and prints nothing', () => { assert.throws(() => T.signBody(json, 'nope', '00')); });
test('keystore JSON contains no plaintext private key', () => { assert.doesNotMatch(json, /BEGIN PRIVATE KEY|"private"/); });
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `node --test packages/fth-x402-site/tools/key-authority_test.mjs`
Expected: FAIL, module not found.

- [ ] **Step 3: Implement both tools** (`node:crypto` scrypt N=2^15, r=8, p=1; `node:readline` with `terminal:true` for the passphrase).

- [ ] **Step 4: Run tests to verify they pass**

Run: `node --test packages/fth-x402-site/tools/key-authority_test.mjs`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add packages/fth-x402-site/tools/key-authority-sign.mjs packages/fth-x402-site/tools/key-authority-new.mjs packages/fth-x402-site/tools/key-authority_test.mjs
git commit -m "rail tools: offline Ed25519 authority keystore and signer for key enrollment"
```

### Task 7: `keys` stream in the anchor job; desk and explorer accept it

**Files:**
- Modify: `unykorn-substrate/unykorn/anchor-uny/anchor-uny-all.mjs` (add `keysStream()`, register as `["keys", keysStream]`)
- Test: `unykorn-substrate/unykorn/anchor-uny/test/streams.test.mjs` (new)
- Modify: `unykorn-desk/src/worker.js:313` (`STREAMS` add `"uny:keys"`, `"uny:bundles"`)
- Test: `unykorn-desk/test/anchored.test.mjs` (new or extend the existing anchored test)
- Modify: `unykorn-chain-explorer/src/queries.js:2-3` (`STREAM_LABEL` add `"uny:keys": "Signing keys"`, `"uny:bundles": "Receipt bundles"`; `PUBLIC_VERIFY_STREAMS` add both)
- Test: `unykorn-chain-explorer/test/queries.test.mjs` (extend)

**Interfaces:**
- Consumes: `GET ${RAIL}/prove/keys/events?from=&limit=500` (Task 5).
- Produces: records `{ type: 'key-event', id: String(e.seq), at: e.at, row: e }` anchored as stream `keys` with state file `uny-keys-state.json` `{ next }` and the same contiguity guards as `truthStream()` (refuse when `total < next` or seq is non-contiguous). Desk receives `stream: "uny:keys"`, `contract: "unykorn_beta"`, `chain_id: 0`, leaves with `ref_type: 'key-event'`, `ref_id: seq`.
- Test seam: `anchor-uny-all.mjs` currently runs at import. Extract the four stream functions plus `keysStream` into `streams.mjs` exporting `makeStreams({ fetch, desk, write, loadState, saveState, RAIL, TRUTH })` and keep `anchor-uny-all.mjs` as the thin runner; tests inject a mock `fetch` and a recording `write`.
- **EVM side, same task (so the Base checkpoint covers the stream):** in `C:\Users\Kevan\dev\blockchain\unykorn-chain` (branch `spec/key-custody-record-rebuild`, no worktree), add the same `keysStream` to `anchor/anchor-all.mjs` using `anchorBatch('keys', records)` from `anchor/core.mjs` with state file `anchor-keys-state.json`, and make `anchor/checkpoint-base.mjs` digest `process.env.CHECKPOINT_STREAMS` (comma list; default `desk,rail,agents,brokers,keys,bundles`) instead of the hard-coded three. A stream with on-chain seq 0 appears in the summary as `{ seq: 0, root: 0x00…00 }` so the digest shape is stable before the first batch. Tests: `anchor/streams.test.mjs` (mock fetch; same three cases as the UNY side) and `anchor/checkpoint-streams.test.mjs` (the summary object lists exactly the configured streams in order; default list is the six names). Existing `anchor/lib.test.mjs` still passes.

- [ ] **Step 1: Write the failing tests**

```js
// streams.test.mjs
test('keysStream anchors new key events from the cursor and advances it', async () => { /* mock /prove/keys/events total 3 → write called once with 3 records of type key-event, saveState('keys', {next:3}) */ });
test('keysStream refuses a non-contiguous seq', async () => { /* events [1,3] → rejects /non-contiguous/, write not called, state untouched */ });
test('keysStream refuses when total is below the cursor', async () => { /* state next 5, total 2 → rejects, write not called */ });
// desk anchored.test.mjs
test('desk accepts stream uny:keys and uny:bundles with contract unykorn_beta', async () => { /* POST /api/ledger/anchored → 200 */ });
test('desk still rejects an unknown stream', async () => { /* stream "uny:nope" → 400 */ });
// explorer queries.test.mjs
test('STREAM_LABEL names the two new streams and chainOf is UnyKorn Chain', () => { assert.equal(Q.STREAM_LABEL['uny:keys'], 'Signing keys'); assert.equal(Q.chainOf('uny:bundles'), 'UnyKorn Chain'); });
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd unykorn/anchor-uny && npm test` · `cd unykorn-desk && npm test` · `cd unykorn-chain-explorer && npm test`
Expected: FAIL on the new tests only.

- [ ] **Step 3: Implement** `streams.mjs` + `keysStream`, the desk `STREAMS` set, the explorer labels.

- [ ] **Step 4: Run all three test suites**

Expected: PASS. Also `node --check unykorn/anchor-uny/anchor-uny-all.mjs` exits 0.

- [ ] **Step 5: Commit in each repo**

```bash
git commit -am "anchor-uny: keys stream (key events from the rail, contiguity guards); streams extracted for tests"
git commit -am "desk: accept uny:keys and uny:bundles anchor streams"
git commit -am "explorer: labels for signing-key and receipt-bundle streams"
```

### Task 8: Explorer Keys section

**Files:**
- Modify: `unykorn-chain-explorer/src/worker.js` (route `GET /api/keys`; page section on proof.unykorn.org)
- Create: `unykorn-chain-explorer/src/keys.js`
- Test: `unykorn-chain-explorer/test/keys.test.mjs`

**Interfaces:**
- Consumes: rail `GET /prove/keys` and `GET /prove/keys/events`; D1 `anchor_leaves WHERE stream='uny:keys'` and `anchors`.
- Produces: `GET /api/keys` → `{ keys: [{ keyId, role, status, valid_from, valid_to, enrolled_seq, enrolled_leaf: { stream:'uny:keys', seq, block, tx } | null, revoked: { effective, leaf } | null }], generated_at }`, cached 60 s. Pure function `keysView(railKeys, railEvents, leafRows, anchorRows)` exported from `keys.js`.
- Page: a "Keys" card listing each key with window and status and a link to the enrollment leaf on chain. Copy uses only the phase-1 sentence from spec section 7. The verify result line "Signing key … published key" becomes "Signed by `<keyId>`, valid at the time (`<status>`)".
- The explorer's own pasted-receipt check currently passes only a key with `status: active`; it becomes time-aware: look the key up in the full list by `key_id` and judge it at the batch anchor time with the same half-open rule (`valid_from <= at < valid_to`, revocation wins); with no batch yet, show "pending anchor" and never "Verified". Test: a receipt under a retired key inside its window verifies; the same receipt with an anchor time after `valid_to` does not.

- [ ] **Step 1: Write the failing tests**

```js
test('keysView joins a key to its enrollment leaf and revocation', () => { /* fixture: 2 keys, 3 events, 3 leaves → key[0].enrolled_leaf.seq === 1; key[0].revoked.effective === '2026-11-15T00:00:00.000Z' */ });
test('a key whose event is not yet anchored shows enrolled_leaf null', () => { /* */ });
test('served page contains no forbidden word', async () => { for (const w of ['HSM','MPC','threshold','tamper-proof','immutable','decentralized']) assert.doesNotMatch(html, new RegExp(w, 'i')); });
```

- [ ] **Step 2: Run to verify fail** — `npm test` → FAIL, `keys.js` missing.
- [ ] **Step 3: Implement** `keys.js`, the route, the section and the verify line.
- [ ] **Step 4: Run to verify pass** — `npm test` → PASS.
- [ ] **Step 5: Commit** — `git commit -am "explorer: Keys section and /api/keys; verify line names the key valid at the time"`

### Task 9: Phase-1 ship receipt, first rotation, acceptance tests 1, 2, 3, 5, 9

**Files:**
- Create: `unykorn-chain/.forge/ship-receipt-1026a-keys.md` (this repo)
- Create (rail repo): `.forge/task-kc9-brief.md`, `deploy/stage-1026a-keys/server-install.sh` following `stage-1019a-verdict` (backup first, SHA256SUMS, `node --check`, `rail-handoff.sh`, rollback script)
- Reference: rail systemd drop-in for `KEYS_ADMIN_KEY` and `KEY_AUTHORITIES` (root-only, values never printed)

**Interfaces:**
- Consumes: everything in Tasks 2 to 8, merged and reviewed on each repo's `feat/key-custody-p1`.
- Produces: the live first rotation and the recorded evidence. No code.

- [ ] **Step 1: Write the ship receipt (before anything moves)**: what goes where (rail release `1026a-keys`, anchor-uny script, desk Worker, explorer Worker), rollback for each, the SHA-256 of `ledger.jsonl`, `ledger.sqlite`, `issuer.key.pem` before. Stop and wait for Kevan's go, recorded in `war-room/RECORDS.md`.
- [ ] **Step 2: Kevan creates the authority keystore** with `key-authority-new.mjs` on the laptop; its `public_key_hex` goes into the rail drop-in as `KEY_AUTHORITIES`. The keystore file is backed up to the two offline USBs like the desk keys (2026-10-05 pattern). Nothing of it reaches the rail.
- [ ] **Step 3: Deploy desk, explorer, anchor-uny, then rail** in that order (consumers before producer); verify served: `GET /prove/keys` returns the bootstrap entry, `GET /prove/keys/events` total 1, desk accepts `uny:keys`.
- [ ] **Step 4: First rotation**: `POST /admin/keys/propose` from the laptop over SSH tunnel; sign `body_hex` with `key-authority-sign.mjs`; `POST /admin/keys/commit`. Wait for the next `*:05/20/35/50` anchor run.
- [ ] **Step 5: Acceptance test 1** — Run: `curl -s https://twin.unykorn.org/prove/keys | jq 'length, .[1].status'` Expected: `2` and `"retired"` once `valid_from` of the new key has passed (before that, `"active"` for both with overlapping windows; record the time).
- [ ] **Step 6: Acceptance test 2** — Run: `curl -s https://twin.unykorn.org/receipts/<a receipt id from before the rotation>/verify | jq '.valid,.key_status,.time_basis,.anchored_at'` Expected: `true`, `"active"` or `"retired"`, `"anchor"`, and an ISO time equal to the `at` of that receipt's `uny:rail` batch on proof.unykorn.org.
- [ ] **Step 7: Acceptance test 5** — Run: journal line `uny:keys: recorded 2 as batch #1 in block N (finalized)`; then `node unykorn/anchor-uny/test/recompute-root.mjs --stream keys --from https://twin.unykorn.org/prove/keys/events` (write this 30-line script in Task 7 if not present) Expected: root printed equals `Anchor.Anchors(blake2("keys"), 1).root` read over `chain.unykorn.ai/api/uny`.
- [ ] **Step 8: Acceptance test 3 (rehearsed on a staging key, not the live issuer)**: enroll a third key with a 1-hour window, revoke it with `effective` = now, sign one test receipt with it on the blue/green idle instance, verify → `valid:false`, reason names the revocation. Record the receipt id.
- [ ] **Step 9: Acceptance test 9** — SHA-256 of `ledger.jsonl`, `ledger.sqlite` after; equal to before except for appended rows (compare line counts and that the before-content is a prefix). Write results into the ship receipt, add the RECORDS.md line, witness the receipt hash (rules/10 step 3) when Kevan funds the 0.001 USDC.
- [ ] **Step 9b: Base digest covers the keys stream** — on the rail, as the anchor user: `node /opt/unykorn-chain/anchor/checkpoint-base.mjs --dry-run` Expected: the printed summary's `streams` object has a `keys` entry (seq 0 or higher) alongside `desk`, `rail`, `agents`, `brokers`, `bundles`.
- [ ] **Step 9c: Destroy the retired key's copies (Kevan's go, irreversible)** — after the retired key's `valid_to` has passed: list every `issuer.key.pem` under `C:\Users\Kevan\GitHub_Audit\UnyKorn-X402-aws` and `C:\Users\Kevan\.g402-wt` with its key id computed from the public key (22 files on 2026-10-26: one with the live id `g402-key-abd1d4075c8eeded` in the main checkout, 21 stray test keys); record each path and the SHA-256 of each public key in the ship receipt; then delete them, and on the rail move the retired PEM out of `data/prove/` to a root-only archive or delete it per Kevan's word. Verify afterwards that `find` returns nothing and that `loadIssuer()` in each worktree now throws (fail-closed from Task 0) instead of minting.
- [ ] **Step 10: Commit the ship receipt** in this repo — `git commit -am "ship receipt 1026a-keys: first rotation live, acceptance tests 1,2,3,5,9, retired key copies destroyed"`

The LinkedIn replies to Richard and Hamna are not sent at Task 9; they wait for Task 17 as well, then go through the posting gate. After Task 9 the first allowed sentence of spec section 7 may be used. Write it into `ADR-0024-key-history-copy.md` in the rail repo `docs/decisions/` as a successor to ADR-0003 (approved and forbidden strings), same task, same commit.

---

## Phase 2 — nightly bundles, off-site copies, rebuild tool

### Task 10: Deterministic day bundle

**Files:**
- Create: `packages/fth-x402-site/_ops_bundle.cjs`
- Test: `packages/fth-x402-site/_ops_bundle_test.cjs`

**Interfaces:**
- Consumes: `_ops_ledger.cjs` `publicPage`/`stats` (receipt rows; add `pageByDay(dayIso): rows[]` using `at` between `day T00:00:00Z` and next day), `_ops_prove.cjs` `LEDGER` lines, `_ops_keys.cjs` `events`, explorer `GET /api/anchors?day=` (Task 11) and desk/explorer checkpoint row.
- Produces:
  - `buildBundle(day: 'YYYY-MM-DD', src: { receipts: rows[], prove: object[], keyEvents: object[], anchors: object, checkpoint: object|null }, outDir): { dir, files: { name, bytes, sha256 }[], manifest_sha256, tar_path, bundle_sha256, counts: { receipts, prove, key_events } }`
  - Files exactly as spec section 4.5: `receipts.jsonl`, `prove.jsonl`, `key-events.jsonl`, `anchors.json`, `checkpoint.json` (`null` written as `{}` when there is no checkpoint for the day), `MANIFEST.json` `{ v:1, day, files:[{name,bytes,sha256}] sorted by name, counts, generated_at }`; `manifest_sha256` = SHA-256 of `canonicalize(MANIFEST without generated_at)`.
  - Tarball `bundle-YYYY-MM-DD.tar.gz` built with the system `tar --sort=name --owner=0 --group=0 --numeric-owner --mtime=@0 -cf - <files> | gzip -n -9`; `bundle_sha256` = SHA-256 of the tarball. Two builds of the same inputs produce the same `bundle_sha256`.
  - JSONL lines use `canonicalize()` of each row so byte order is stable.

- [ ] **Step 1: Write the failing tests**

```js
test('same inputs produce the same bundle_sha256 twice', () => { const a = B.buildBundle(day, src, d1), b = B.buildBundle(day, src, d2); assert.equal(a.bundle_sha256, b.bundle_sha256); });
test('a day with zero receipts still produces every file and a manifest', () => { const r = B.buildBundle(day, { receipts: [], prove: [], keyEvents: [], anchors: { batches: [] }, checkpoint: null }, dir); assert.deepEqual(r.files.map((f) => f.name), ['MANIFEST.json','anchors.json','checkpoint.json','key-events.jsonl','prove.jsonl','receipts.jsonl']); assert.equal(r.counts.receipts, 0); });
test('bundle rows are the public view only: no personal-data field survives', () => { const r = B.buildBundle(day, { receipts: [rawRowWithExtras], prove: [], keyEvents: [], anchors: { batches: [] }, checkpoint: null }, dir); const row = JSON.parse(fs.readFileSync(path.join(r.dir, 'receipts.jsonl'), 'utf8')); for (const k of ['payer_email','email','ip','user_agent','name','phone','address']) assert.equal(k in row, false, k); assert.deepEqual(Object.keys(row).sort(), Object.keys(L.publicView(rawRowWithExtras)).sort()); });
test('manifest hashes match the files on disk', () => { for (const f of r.files) assert.equal(sha256(fs.readFileSync(path.join(r.dir, f.name))), f.sha256); });
test('flipping one byte in receipts.jsonl changes bundle_sha256 and fails manifest check', () => { /* use B.checkManifest(dir) → { ok:false, file:'receipts.jsonl' } */ });
```

- [ ] **Step 2: Run to verify fail** — `node --test packages/fth-x402-site/_ops_bundle_test.cjs` → FAIL, module not found.
- [ ] **Step 3: Implement** `_ops_bundle.cjs` with `buildBundle` and `checkManifest(dir): { ok, file? }`; `pageByDay` in `_ops_ledger.cjs` (one SQL: `SELECT body FROM receipts WHERE at >= ? AND at < ? ORDER BY seq`).
- [ ] **Step 4: Run to verify pass** — PASS, 4 tests; also `node --test packages/fth-x402-site/_ops_ledger_sqlite_test.cjs` still PASS.
- [ ] **Step 5: Commit** — `git commit -am "rail: deterministic nightly bundle (files, manifest, reproducible tar.gz)"`

### Task 11: Explorer `/api/anchors?day=` for the bundler

**Files:**
- Modify: `unykorn-chain-explorer/src/worker.js` (route), `src/queries.js` (query)
- Test: `unykorn-chain-explorer/test/anchors-day.test.mjs`

**Interfaces:**
- Produces: `GET /api/anchors?day=YYYY-MM-DD` → `{ day, batches: [{ stream, seq, root, prev_root, count, first_ref, last_ref, tx, block, chain_id, contract, at, leaves: [{ leaf, ref_type, ref_id, idx }] }], checkpoint: { block, block_hash, digest, summary, base_tx, base_block, at } | null }` for every stream whose `at` falls in the UTC day; 400 on a malformed day; cached 300 s; leaves capped at 1000 per batch (the desk cap).
- Pure function `anchorsForDay(day, anchorRows, leafRows, checkpointRow)` exported from `queries.js`.

- [ ] **Step 1: Write the failing tests** — `anchorsForDay` groups leaves under their batch; a batch at `23:59:59Z` is in the day and one at `00:00:00Z` of the next day is not; malformed day → 400.
- [ ] **Step 2: Run to verify fail**, **Step 3: Implement**, **Step 4: Run to verify pass** (`npm test`).
- [ ] **Step 5: Commit** — `git commit -am "explorer: /api/anchors?day= gives the bundler every batch, leaf and checkpoint of a UTC day"`

### Task 12: Uploaders — S3 Object Lock and IPFS pin

**Files:**
- Create: `packages/fth-x402-site/_ops_bundle_s3.cjs`, `packages/fth-x402-site/_ops_bundle_ipfs.cjs`
- Test: `packages/fth-x402-site/_ops_bundle_upload_test.cjs`
- Modify: `packages/fth-x402-site/package.json` (add `@aws-sdk/client-s3` exact pin; `package-lock.json` committed)

**Interfaces:**
- Produces:
  - `putS3(tarPath, { bucket, key, client? }): Promise<{ s3_key, s3_version_id, s3_etag, object_lock_mode, retain_until }>` — `PutObject` then `HeadObject`; throws `Error('object_lock_missing')` unless `ObjectLockMode === 'COMPLIANCE'`. Env: `BUNDLE_S3_BUCKET` (the dedicated bucket `genesis402-bundles`, created by the HSBC/FTH session after GATE-11 with Object Lock on, Compliance, default retention 90 days), `BUNDLE_S3_PREFIX` (default `genesis402/`), `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY` of an IAM user allowed `s3:PutObject`, `s3:GetObject`, `s3:ListBucket` only (no delete), region `us-east-1`. `client` injectable for tests; the task's tests never touch AWS. The hand-off note to the HSBC/FTH session (bucket name, policy JSON, region, retention) is written in this task as `docs/runbooks/BUNDLE-MIRROR.md` and sent with `SendMessage` before Task 17.
  - `pinIpfs(tarPath, { jwt, fetch? }): Promise<{ cid, size }>` — `POST https://api.pinata.cloud/pinning/pinFileToIPFS` (multipart, name = file name), reads `IpfsHash`; then `HEAD https://ipfs.io/ipfs/<cid>` with up to 5 attempts 30 s apart, throws `Error('cid_not_resolving')` after the fifth. Env `PINATA_JWT`. `fetch` injectable.

- [ ] **Step 1: Write the failing tests** — fake S3 client whose `HeadObject` returns `COMPLIANCE` → ok; returns no lock → throws `object_lock_missing`; fake fetch returning `IpfsHash` then HEAD 200 → `{ cid }`; HEAD 404 five times → `cid_not_resolving`; neither module reads a key from argv.
- [ ] **Step 2: Run to verify fail**, **Step 3: Implement** (install `npm i -E @aws-sdk/client-s3@<version>`), **Step 4: Run to verify pass**.
- [ ] **Step 5: Commit** — `git commit -am "rail: bundle uploaders — S3 Object Lock (COMPLIANCE required) and IPFS pin with gateway check; @aws-sdk/client-s3 pinned"`

### Task 13: Nightly runner, `/bundles` route, systemd timer

**Files:**
- Create: `packages/fth-x402-site/bin/bundle-nightly.cjs`, `packages/fth-x402-site/deploy/genesis402-bundle.service`, `packages/fth-x402-site/deploy/genesis402-bundle.timer` (`OnCalendar=*-*-* 00:30:00 UTC`, `Persistent=true`)
- Modify: `packages/fth-x402-site/task-server.js` (route `GET /bundles?from=&limit=`; add to free endpoint lists)
- Create: `packages/fth-x402-site/_ops_bundle_index.cjs`
- Test: `packages/fth-x402-site/_ops_bundle_nightly_test.cjs`

**Interfaces:**
- Consumes: Tasks 10, 11, 12.
- Produces:
  - `runNightly({ day = yesterdayUtc(), deps }): Promise<{ day, bundle_sha256, cid, s3_key, s3_version_id, skipped: boolean }>` — builds the bundle; if `index.has(day)` with the same `bundle_sha256` → `skipped: true`, no upload, no new index line (Review Focus 5); otherwise upload to S3 **and** IPFS, and only when both succeed append one line to `PROVE_DIR/bundles/index.jsonl`: `{ seq, day, bundle_sha256, manifest_sha256, cid, s3_key, s3_version_id, s3_etag, counts, at }`. If either upload fails, nothing is appended and the process exits 1 (the timer retries next night; `Persistent=true` also runs a missed night).
  - Same run, after the bundle: `ledger.backup(path.join(PROVE_DIR, 'backups', 'ledger-' + day + '.sqlite'))`, uploaded with `putS3` under prefix `private/` only (no IPFS, no stream leaf); its SHA-256 is added to the index line as `ledger_backup_sha256` and its S3 version as `ledger_backup_s3_version_id`. A backup upload failure fails the night like a bundle upload failure. Local backups older than 7 days are deleted after the next successful upload.
  - `GET /bundles?from=N&limit=M` → `{ from, limit, total, bundles: index lines }` paged like key events (the `private/` backup fields are included; they carry no secret, only hashes and ids).
  - Alert: when the newest index line is older than 48 hours, `rail-guardian.cjs` raises `warn` `bundle_stale` (one new check in its existing checks list).

- [ ] **Step 1: Write the failing tests** — second run for the same day is `skipped:true` and index length unchanged; S3 failure → rejects and index unchanged; IPFS failure → rejects and index unchanged; success appends exactly one line with `seq` incremented; `/bundles` pages.
- [ ] **Step 2: Run to verify fail**, **Step 3: Implement**, **Step 4: Run to verify pass** (`node --test packages/fth-x402-site/_ops_bundle_nightly_test.cjs packages/fth-x402-site/_ops_rail_guardian_delivery_watch_test.cjs`).
- [ ] **Step 5: Commit** — `git commit -am "rail: nightly bundle runner (idempotent by hash, both uploads or nothing), /bundles index, timer units, stale-bundle alert"`

### Task 14: `bundles` stream in the anchor job

**Files:**
- Modify: `unykorn-substrate/unykorn/anchor-uny/streams.mjs` (add `bundlesStream()`), `anchor-uny-all.mjs` (register `["bundles", bundlesStream]`)
- Test: `unykorn-substrate/unykorn/anchor-uny/test/streams.test.mjs` (extend)

**Interfaces:**
- Consumes: `GET ${RAIL}/bundles?from=&limit=500`.
- Produces: records `{ type: 'bundle', id: String(b.seq), at: b.at, row: b }` on stream `bundles`, state `uny-bundles-state.json`, same contiguity guards as `keysStream`. EVM side in the same task: `bundlesStream` in `unykorn-chain/anchor/anchor-all.mjs` (state `anchor-bundles-state.json`), tests in `anchor/streams.test.mjs`; `bundles` is already in the default `CHECKPOINT_STREAMS` from Task 7.

- [ ] **Step 1: Write the failing tests** — mirrors Task 7's three `keysStream` tests for `bundlesStream`.
- [ ] **Step 2: Run to verify fail**, **Step 3: Implement**, **Step 4: Run to verify pass** (`npm test`; `node --check anchor-uny-all.mjs`).
- [ ] **Step 5: Commit** — `git commit -am "anchor-uny: bundles stream (nightly bundle hashes from the rail)"`

### Task 15: `g402-rebuild` in `@genesis402/verify`

**Files:**
- Create: `packages/g402-verify/src/anchor.ts`, `packages/g402-verify/src/rebuild.ts`, `packages/g402-verify/bin/g402-rebuild.ts`
- Modify: `packages/g402-verify/src/index.ts` (export), `package.json` (`bin.g402-rebuild`)
- Test: `packages/g402-verify/test/anchor.test.ts`, `packages/g402-verify/test/rebuild.test.ts`, fixtures under `test/fixtures/bundle-2026-10-20/` generated by a new `test/make-bundle-fixture.ts` that calls the rail's `_ops_bundle.cjs` so the two implementations are checked against each other.

**Interfaces:**
- Produces:
  - `anchor.ts`: `canonicalAnchor(v): string` (the `anchor-uny/lib.mjs` canonical, which differs from JCS in number handling only for non-finite values; port exactly), `leafOf(type: string, row: unknown): string`, `merkleRoot(leaves: string[]): string`, `unyStreamId(name: string): string` (blake2b-256 of the name, implemented with `node:crypto` `blake2b512` truncated is NOT equal; use the 32-byte blake2b from `node:crypto` `createHash('blake2b512')` only if the pallet uses 512 — it uses 256, so implement blake2b-256 in `src/blake2b.ts`, 120 lines, RFC 7693, tested against the known id of `"rail"` read from chain state).
  - `rebuild.ts`: `rebuild(opts: { bundleTar: string, unyRpc: string, baseRpc: string, offline?: boolean }): Promise<RebuildReport>` where `RebuildReport = { day, manifest_ok, files_ok: string[], files_bad: string[], batches: { stream, seq, root_recomputed, root_on_chain, ok }[], checkpoint: { digest_recomputed, digest_on_base, ok } | null, receipts: { total, signature_ok, key_valid_at_time, bad: { receipt_id, reason }[] }, verdict: 'Verified' | 'Not verified', not_checked: string[] }`.
  - Chain read: JSON-RPC `state_getStorage` of `twox128("Anchor") ++ twox128("Anchors") ++ blake2_128concat(streamId) ++ twox64concat(seq LE u64)` and SCALE-decode `AnchorRecord { root:[u8;32], prev_root:[u8;32], count:u64, first_ref:u64, last_ref:u64, block:u32 }` (field order from `pallet-anchor/src/lib.rs` `AnchorRecord`; confirm and pin in the test).
  - Base read: `eth_getTransactionByHash(base_tx)`; calldata must be `0x` + hex("UNYKORN1") + digest + 8-byte block; digest must equal `keccak256(utf8(checkpoint.summary))` (keccak implemented in `src/keccak.ts`, 80 lines, tested against the known digest in `war-room/deploys/2026-10-25/BESU-NODE1-TAILNET-RECEIPT.md`, `0x8aa4b6fe…69bf` for block 672044 once the full value is copied into the fixture).
  - Receipt check: each `receipts.jsonl` row's `signature` verified with `verifyEd25519` against the key in `key-events.jsonl` (or the keys fetched from the bundle's own events only, never from the rail), and `validAt` judged at the `at` of the batch in `anchors.json` whose leaf is that receipt (half-open, revocation wins); a receipt with no batch in the bundle is reported `pending_anchor` and the verdict is `Not verified` with `not_checked` naming it.
  - `bin/g402-rebuild.ts bundle-YYYY-MM-DD.tar.gz --uny https://chain.unykorn.ai/api/uny --base https://mainnet.base.org` prints the report as JSON and exits 0 only on `Verified`.

- [ ] **Step 1: Write the failing tests**

```ts
test('leafOf and merkleRoot match the anchor-uny fixture', () => { assert.equal(A.leafOf('receipt', fx.row), fx.leaf); assert.equal(A.merkleRoot(fx.leaves), fx.root); });
test('unyStreamId("rail") equals the id read from chain in the fixture', () => { assert.equal(A.unyStreamId('rail'), fx.streamIdRail); });
test('rebuild of the fixture bundle is Verified with mocked chain and Base', async () => { const r = await R.rebuild({ bundleTar, unyRpc: mockUny, baseRpc: mockBase }); assert.equal(r.verdict, 'Verified'); assert.deepEqual(r.not_checked, []); });
test('one flipped byte in receipts.jsonl → Not verified, names the file', async () => { /* files_bad contains 'receipts.jsonl', exit code 1 from bin */ });
test('a receipt whose key_id has no enrollment → Not verified, reason key not enrolled', async () => { /* */ });
test('rebuild never contacts the rail host', async () => { /* mocked fetch records hosts; assert none match twin.unykorn.org */ });
```

- [ ] **Step 2: Run to verify fail** — `npm test` → FAIL, modules missing.
- [ ] **Step 3: Implement** `blake2b.ts`, `keccak.ts`, `anchor.ts`, `rebuild.ts`, the bin, the fixture generator.
- [ ] **Step 4: Run to verify pass** — `npm test` → PASS; `node bin/g402-rebuild.ts test/fixtures/bundle-2026-10-20.tar.gz --uny mock --base mock` prints `"verdict":"Verified"`.
- [ ] **Step 5: Commit** — `git commit -am "g402-rebuild: rebuild a nightly bundle and check it against UnyKorn Chain and Base offline from the rail"`

### Task 16: Explorer Bundles section

**Files:**
- Modify: `unykorn-chain-explorer/src/worker.js` (route `GET /api/bundles`; page section), `src/queries.js`
- Test: `unykorn-chain-explorer/test/bundles.test.mjs`

**Interfaces:**
- Consumes: rail `GET /bundles`, D1 leaves for `uny:bundles`.
- Produces: `GET /api/bundles` → `{ bundles: [{ day, bundle_sha256, cid, ipfs_url: 'https://ipfs.io/ipfs/<cid>', s3_key, s3_version_id, leaf: { seq, block, tx } | null, counts }], rebuild: { tool: 'npx @genesis402/verify g402-rebuild', source: 'https://github.com/FTHTrading/unykorn-control/tree/main/packages/g402-verify' } }`. Page card "Bundles" with per-day rows and the exact command to rebuild. Copy: the phase-2 sentence from spec section 7 only.

- [ ] **Step 1: Write the failing tests** — join of bundle to its leaf; a bundle not yet anchored shows `leaf:null`; forbidden-word scan on the served HTML.
- [ ] **Step 2: Run to verify fail**, **Step 3: Implement**, **Step 4: Run to verify pass**.
- [ ] **Step 5: Commit** — `git commit -am "explorer: Bundles section with download, CID and rebuild command"`

### Task 17: Phase-2 ship receipt, bucket and pin setup, acceptance tests 6, 7, 9

**Files:**
- Create: `unykorn-chain/.forge/ship-receipt-1026b-bundles.md` (this repo)
- Create (rail repo): `.forge/task-kc17-brief.md`, `deploy/stage-1026b-bundles/server-install.sh`, `docs/runbooks/BUNDLE-MIRROR.md` (bucket, IAM user policy JSON, Object Lock default retention 1 year COMPLIANCE, Pinata account, drop-in names)

- [ ] **Step 1: Write the ship receipt** (what, where, rollback, before-hashes). Wait for Kevan's go on: GATE-11 closed (precondition), S3 Object Lock retention (irreversible, F-KC-4), the pinning contract (F-KC-3), the deploy.
- [ ] **Step 2: Bucket hand-off, not creation**: confirm with the HSBC/FTH session (SendMessage) that `genesis402-bundles` exists with Object Lock enabled at creation, Compliance, default retention 90 days, versioning on, and that the IAM user has the three actions only; record the bucket ARN, the policy and the receipt reference it gives in `docs/runbooks/BUNDLE-MIRROR.md`. This workstream creates nothing in AWS (F-KC-5).
- [ ] **Step 3: Deploy explorer (Task 11, 16), anchor-uny (Task 14), rail (Tasks 10, 12, 13)**; verify served `GET /bundles` total 0; run `sudo systemctl start genesis402-bundle.service` once by hand for yesterday.
- [ ] **Step 4: Acceptance test 6** — Run: `aws s3api head-object --bucket <b> --key genesis402/bundles/bundle-<day>.tar.gz --profile deployer | jq '.ObjectLockMode'` Expected: `"COMPLIANCE"`. Run: `aws s3api delete-object --bucket <b> --key <same> --version-id <v> --profile deployer` Expected: `AccessDenied`. Run: `curl -sI https://ipfs.io/ipfs/<cid> | head -1` Expected: `HTTP/2 200`. Run: journal `uny:bundles: recorded 1 as batch #1`; the leaf's row `bundle_sha256` equals `sha256sum` of the downloaded tarball.
- [ ] **Step 5: Acceptance test 7** — on the laptop with `127.0.0.1 twin.unykorn.org` in the hosts file: `npx @genesis402/verify g402-rebuild bundle-<day>.tar.gz --uny https://chain.unykorn.ai/api/uny --base https://mainnet.base.org` Expected: `"verdict":"Verified"`, exit 0. Flip one byte with `printf '\x00' | dd of=copy.tar.gz bs=1 seek=100 conv=notrunc`, rerun: `"verdict":"Not verified"`, `files_bad` names the file, exit 1. Remove the hosts entry.
- [ ] **Step 6: Acceptance test 9** — before/after hashes of the receipt logs in the ship receipt; RECORDS.md line; witness when funded.
- [ ] **Step 7: Commit the ship receipt and runbook** — `git commit -am "ship receipt 1026b-bundles: nightly mirror live on S3 Object Lock + IPFS, rebuild verified offline"`

After Task 17 the second allowed sentence of spec section 7 may be used; add it to ADR-0024 as an amendment in the same commit as the ship receipt in the rail repo.

---

## Self-review (done at writing time)

- **Spec coverage, phases 1 and 2:** 4.2 keys stream → Tasks 2, 5, 7; 4.3 rotation → Tasks 3, 5, 6, 9; 4.5 mirror and rebuild → Tasks 10 to 15, 17; 4.6 proof site → Tasks 8, 16; section 6 failure paths → Tasks 2, 3, 4, 10, 13, 15; section 7 claims → ADR-0024 in Tasks 9 and 17; section 8 tests 1, 2, 3, 5, 9 → Task 9, tests 6, 7, 9 → Task 17, test 4 → Task 5, test 8 is phase 3 (not in this plan).
- **Deviations from the spec, stated:** `sig_council` in phase 1 is produced by a configured authority keystore on the laptop (Task 6), not by a Council member's hardware wallet, because Council membership is set in phase 3; the field names are unchanged so phase 3 only swaps the signer. The bundle's `checkpoint.json` reads the desk/explorer checkpoint of the record chain (what Base covers), as the spec says; UnyKorn Chain batches are checked against chain state directly.
- **Amended 2026-10-26 after the HSBC/FTH live-inventory review:** Task 0 reads Council.Members and Sudo.Key and tests that `registryEntry` cannot mint; Task 1 fixes the two substrate docs; Task 5 adds `/.well-known/g402-keys.json`; Tasks 7 and 14 add the EVM-side streams and `CHECKPOINT_STREAMS` so the Base digest covers them; Task 8 makes the explorer's own key check time-aware; Task 9 destroys the retired key's laptop copy and 21 stray test keys on Kevan's go; Task 13 mirrors the nightly SQLite backup to the private prefix; rail base corrected to `rail-stellar-1`.
- **Amended 2026-10-26 after the relayed decision (spec section 0):** Task 0 added (fail-closed key fetch ships alone first); `verdict` and `g402-rebuild` judge key validity at the batch anchor time, with `pending_anchor` for an unanchored receipt (Tasks 4, 5, 15); the mirror bucket is dedicated, Compliance, 90-day initial retention, created by the HSBC/FTH session after GATE-11 (Tasks 12, 17); no AWS resource is created here; the LinkedIn replies wait for Task 17 and the posting gate. Phase 4 (KMS) is outside this plan and now targets AWS KMS `ECC_NIST_EDWARDS25519` for the receipt key.
- **Type consistency:** `KeyEntry` (Task 2) is the type returned by `registry()` (Task 3), consumed by `verdict` (Task 4), served by `/prove/keys` (Task 5), read by the explorer (Task 8) and by `rebuild` from `key-events.jsonl` (Task 15). `validAt` signature is identical in Tasks 2, 4, 5. Stream names `keys`/`bundles` on chain, `uny:keys`/`uny:bundles` on the desk and explorer, everywhere.
- **Review Focus:** all five lines have a test in the task named.
- **Proportion:** plan is about 1.6× the spec; code blocks are test names and assertions, no function bodies.
