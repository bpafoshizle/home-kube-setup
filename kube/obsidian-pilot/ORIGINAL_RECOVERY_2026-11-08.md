# Controlled original-state recovery — 2026-11-08

**Later checkpoint:** [controlled application restart](APPLICATION_RESTART_2026-11-08.md)
has now passed; both applications run with private read-only Cortex access. The
offline stage and its next-boundary text below describe the earlier stopping point.

## Approval and bounded plan

The saved human approval and continuation request authorize controlled same-worker
recovery/restart, subject to fresh safety checks. The **first writable stage** is
deliberately narrower: one exact-UID, non-retrying recovery Job on `bletchley002`,
while the application Deployment stays zero, source maintenance hold stays true,
and no application owner grant or endpoint is activated.

1. Reverify the independent protected key against the immutable Secret. Reverify
   authenticated retained capture and inventory using a read-only destination-only
   helper; check RAM-extracted SQLite copies with pinned Cortex SQLite 3.53.4.
2. Refresh cluster, bound Retain claims, source PV normal mount policy, healthy
   selected worker and all-four-worker stable-IQN/no-session/no-pilot-mount checks.
   Review fresh DSM storage/SAN health. No physical disruption or NAS change.
3. Acquire a new exclusive exceptional transaction, never steal/reuse a prior
   lease or fabricate a successful stop proof for the original failed owner.
4. Create the helper scheduling-gated. Release only its exact UID/resourceVersion
   after repeated idle checks. **Normal writable ext4 mounting may replay the
   original filesystem journal.** This is not `fsck` repair or a raw-LUN rollback;
   the retained logical no-replay capture does not preserve the raw journal.
5. Before opening any original SQLite DB, wait for fresh independent actual
   device/serial/LUN/ext4 UUID/capacity and mount proof bound to UID/node/transaction.
   Verify other workers idle and protected `lost+found` empty. No capability/API
   token is given to the non-root helper.
6. Authenticate/extract the retained capture into unswapped private tmpfs. Compare
   original vault/LiveSync/Cortex logical trees to the capture **after mounting**;
   any difference refuses rather than choosing an automatic rollback/repair.
   Original vault/LiveSync and capture storage are read-only mounts.
7. Open only existing original SQLite files with the pinned native 3.53.4 binding;
   require integrity/foreign-key checks, existing WAL mode and empty persisted
   OAuth authorization tables. Perform bounded WAL TRUNCATE checkpoints and
   reopen/recheck/fsync. No app schema migration/bootstrap, auth/session activation,
   credential rotation or daemon/remote synchronization is included.
8. Verify NFS roots unchanged; remove only this RAM extraction. Require actual
   exit 0 before UID-preconditioned helper cleanup, all-worker unmounted/session
   release checks and exact transaction cleanup. Failure retains the exceptional
   hold/lease for investigation; never retry automatically or force/lazy-unmount.

This stage does **not** finish application recovery. Before a new application Pod
is released, review current remote CouchDB and local reconciliation/queue state,
preserve conflict/deletion semantics and validate current credentials privately.
Keep Cortex initially read-only and endpoint access held until fresh auth/API/index
and sync checks pass. No archived owner grant or archived auth state is restored.

## Fresh preflight evidence

- API reachable directly with normal Kubernetes TLS validation; no tunnel needed.
- All five nodes Ready. Deployment zero, scheduling gate retained; all four workers
  have the expected distinct IQNs, no sessions and no pilot mounts.
- Protected ignored 32-byte local key matches immutable `recovery-capture-key`.
- Read-only verification helper UID `339be1a7-cba1-4e05-8b7f-a0b5509be773`
  completed on `bletchley002`, then Job/Pod/ConfigMap removed. No original source
  claim mounted, no iSCSI session established, no app started.
- Retained capture authenticated and unchanged: 131 files / 4547349 bytes,
  inventory SHA-256
  `75a10e47166df98f38e8070b2af21ca0cdffe9b4c6fea2af054d443f1f360f9c`.
- Both RAM-extracted DB copies passed integrity/foreign-key checks on **3.53.4**.
  `clients`, `refresh_tokens`, `revoked_tokens`, `consumed_refresh_tokens` and
  `revoked_clients` each contain zero rows. This is captured-state evidence, not
  proof of original WAL recovery or permission to expose the endpoint.
- Existing trusted DSM session: Storage Manager Healthy, Volume 1 about 1.1 TB
  free; SAN services Healthy, pilot LUN Healthy, target Ready, zero connections.
  This does not explain the original EIO or establish end-to-end crash durability.

## Execution result

**Original-state recovery completed; application remains offline.**

- Transaction `original-recovery-e5c33b3f-d816-4ca4-83b4-59acab3d3b7c`;
  Job `original-recovery-2239ce58f242`, exact Pod UID
  `9d02bb32-7ce8-4ca1-b01b-18ae868ec74d`, `bletchley002`.
- Independent exact device/serial/LUN/ext4 UUID/capacity and writable ext4 mount
  proof passed, with the other three workers idle and protected `lost+found`
  empty. The normal mount allowed kernel journal recovery; no evidence establishes
  whether any journal replay was actually needed. No filesystem repair command ran.
- Before opening original SQLite, all three logical source trees matched the
  authenticated capture after mounting. Nothing was restored from the archive.
- Original `oauth.db` and `index.db`: native **SQLite 3.53.4**, integrity and
  foreign-key checks passed; WAL TRUNCATE checkpoints completed without busy or
  remaining frames; close/reopen checks passed; main files and directory fsynced.
  All five persisted OAuth authorization tables were empty before/after recovery.
- Vault and complete LiveSync state tree hashes remained unchanged. No LiveSync
  daemon, remote replication, Cortex server, credential rotation, state bootstrap,
  schema migration or old authorization/grant activation occurred. The original
  failed owner still has **no successful clean-stop proof**.
- Helper exited **0** after private tmpfs extraction cleanup. Its exact Job/Pod,
  ConfigMap and transaction lease were removed with UID preconditions. All four
  workers again passed stable-IQN/no-session/no-pilot-mount checks. Source PV normal
  options unchanged, application readback **0/0**, source hold/gate still intact.
- **102 Node + 53 Python tests (155)** and Helm lint passed. New original-recovery
  policy tests cover wrong/stale identities, incomplete worker/directory proof,
  nonempty auth tables, incompatible/corrupt DB reports and incomplete checkpoints;
  manifest tests cover read-only NFS/capture, writable Cortex only, exact-worker
  gating, no app/retry/API authority, non-root execution and RAM workspace.

## Next boundary

The saved approval still covers controlled same-worker application recovery after
fresh checks; it is not exhausted or replaced by this narrower staged recovery.
Next review remote CouchDB versus current local sync/reconciliation/queue state
without starting replication, then plan one exact new application UID on the same
healthy worker. The vault/LiveSync comparison here proves no local rollback or
empty-state substitution, **not** current remote convergence or absence of pending
conflicts/deletions. Revalidate current static bearer and missing/wrong-token
denial before endpoint activation; do not restore archived auth or owner grants.

Weekly backup/controller/retention, human key escrow, full synthetic restore and
remaining acceptance/cutover gates are unchanged. Original transport root cause
is unknown. No Git push/history rewrite or unrelated working-tree change occurred.
