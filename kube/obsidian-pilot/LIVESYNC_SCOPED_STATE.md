# LiveSync 1.0.52 guard and proposed synthetic retest

**Local only.** The [December 1 evidence](https://github.com/bpafoshizle/home-kube-setup/issues/72#issuecomment-7329517296)
is the runtime handoff. No old pilot storage, proof/grant, encrypted capture,
credentials, shared CouchDB or real vault is part of this work.

## Guard contract

The chart opts in only with the reviewed 1.0.52 image index `sha256:cf9c28ca544e5e84e8825185a81032559c5503ad812c6cd66be4a714bca78a4f`
(ARM64 child `sha256:8bc31ed8eed882e41793e2ff3b589e07a144d60069edd6ad63b5a5ca66c0b52f`).
The existing mount, identity, capacity and exact-owner checks still apply.
The chart rejects old `requiredState` overrides and recovery-proof projections
with this image. The historical image and values are not a rollout plan.

- Scoped files live in `/data/.livesync/runtime/scopes/<sha256(local database name)>/<sha256(/vault)>/`.
  The local database is `headless-vault` plus `-<additionalSuffixOfDatabaseName>`
  when the stored suffix is nonempty. The pinned CLI's fresh rebuild selected
  `headless-app` as the suffix, so its active LevelDB was
  `headless-vault-headless-app-livesync-v2`, even though an unsuffixed directory
  also existed. The CouchDB database name is not a scope input.
- The active `keyvalue-db.json` must be an object and `storage-events.json` an
  event array. The device-level `.livesync/runtime/local-storage.json` remains
  unscoped and must be a string map. The selected LevelDB must have a `CURRENT`
  entry pointing to a nonempty manifest. These are structural checks, not
  integrity, convergence, or evidence of a clean stop.
- Existing private settings must match the configured CouchDB URI, database
  and user and the pilot settings policy. The scoped initialization receipt
  (`.pilot-sync-initialized.json`) must match `vault`, `initialized: true`,
  `layout: "1.0.52"`, `database` (remote), `databaseName` (local including
  suffix), and `vaultPath: "/vault"`. Only explicit synthetic bootstrap may
  stamp it after verification. The guard doesn't make or import runtime state,
  consult legacy queue/KV files, or allow the CLI to finish pending
  reconstruction during ordinary startup.

Local verification: 118 Node tests, 64 Python tests, Helm lint/render and
whitespace checks passed. The pinned ARM64 image on disposable Docker tmpfs
mounts generated the scoped files after rebuild and a watched edit. The guard
accepted that state, the guarded daemon stopped with exit 0, and the wrapper
refused both legacy-only and zero-byte active KV fixtures before starting a
child. A trial using `--write-settings` refused on identity; rebuilding without
it preserved the explicitly provisioned settings and selected the correct
suffix. This is not a Kubernetes shutdown or NAS durability result.

## Caller audit

| Caller | Consequence |
|---|---|
| `livesync-bootstrap.mjs`, `livesync-complete-bootstrap.mjs`, `livesync-bookkeeping.mjs` | Historical pilot-only jobs and old initialized/observed-file bookkeeping. The old bootstrap calls `sync` without `--vault /vault`, which can select `/data` as the vault in 1.0.52. Do not use these jobs for the retest. A fresh synthetic bootstrap must use the same mounted paths as the daemon, let the pinned CLI materialize state, exercise the watcher, stop cleanly and validate the actual scope before stamping the new receipt. Never manufacture an empty queue or KV to clear a guard failure. |
| `inspect-livesync-state.mjs`, chart probes, `validate-restarted.mjs` | The old inspector reports the legacy vault snapshot and stops walking before scoped files; it is not 1.0.52 health evidence. Cortex `/healthz` does not check LiveSync. The guard gives structural startup/runtime refusal, not backlog, conflict or sync progress. Use sanitized scoped-state and independent exact-fetch observations in the retest; meaningful health remains open. |
| `reconcile-preflight.mjs`, `restart-premount.mjs` | Historical original-owner path. Preflight reads the unscoped JSON and opens the unsuffixed LevelDB on a RAM copy; init binds the old tree/proof. Not valid for the scoped image or a replacement owner. Do not run them against the candidate. A future scoped reconciliation must use the selected suffix/scope and fresh owner/reconciliation evidence. |
| `capture-recovery.py`, `recovery-capture.mjs`, `backup-archive.mjs` | The exceptional caller reads the historical guard requirements from `pilot-values.yaml` and checks the old observation/queue. It remains historical, not a weekly backup adapter. The archive core already captures complete roots, including hidden files and nested directories. A future coordinated scoped adapter must establish positive clean exits, verify scoped state on the stopped roots without opening live DBs, and include the whole state and configuration roots. On restore, a different mount path selects a different scope; never treat a new scope or a different suffix as a successful restore. |

## Proposed in-cluster retest — separate approval required

**Boundary:** one temporary namespace and one preselected healthy ARM64 worker,
one owner at a time, a **60-minute cap** including cleanup. Use two brand-new
disposable NAS-backed NFS claims for the working vault and LiveSync state, with
verified distinct PVs/paths, and a private disposable CouchDB 3.5.1 instance
with its own fresh credentials and database. No Cortex, iSCSI, ingress or public
endpoint; no reference to the old release, claims, storage roots, proof/grant,
secrets, shared CouchDB or capture. No agent/runtime write enablement on the
held pilot. Test writes are limited to the fresh synthetic roots and database.

1. Verify the held pilot still reads 0/0 without modifying it. Inventory the
   exact test PVC/PV/source identities, mount paths, worker and DB endpoint.
   Verify the test network boundary and credentials before starting. Do not
   assume NetworkPolicy enforcement or install networking infrastructure.
   Use bounded standalone test Pods with no API token, no automatic retries,
   and the chart's non-root LiveSync security context and resource limits.
   Require fresh exact-UID release for each synthetic owner only.
2. In a one-off synthetic bootstrap, seed a few known notes and initialize
   using only the isolated DB. A fresh rebuild persists its selected suffix
   without `--write-settings`; do not allow a general settings rewrite.
   Check byte-exact fetch from a fresh peer,
   exercise one watched edit, and require a second fresh peer to fetch it
   byte-for-byte. Observe the actual bootstrap daemon exit 0; check valid
   scoped files, settings, queue state and LevelDB before stamping the receipt.
   Check missing/wrong-scope, legacy-only and malformed cases on disposable
   fixture copies with no database path to the test peer, and verify no child
   starts. Do not corrupt the positive test's state.
3. Run the guard on the actual test NFS mounts. Arm termination evidence
   before stopping; require actual container exit 0 and no forced stop.
   With the first owner gone and mounts released, remount the same fresh
   claims on the same worker under a new synthetic UID/grant, verify exact
   reads, valid active JSON and queue state, then require a second guarded
   exit 0. Record image/arch, mount identity, UID, timings, exact comparisons,
   queue counts and bounded sanitized kernel/guard evidence, not note contents,
   raw exception output or credentials.
4. Stop on any mismatch, timeout, unexpected consumer, I/O error or uncertain
   exit; no retry or replacement on uncertain ownership. Positively verify
   consumer/session/mount cleanup before removing only inventoried temporary
   objects and provisioned scratch storage. If teardown is uncertain, isolate
   the test state and report it. Recheck that the held pilot remained unchanged.

A pass would qualify only the bounded LiveSync guard/watcher/clean-restart path
on the tested setup. It would not qualify crash durability, Cortex/iSCSI, backup
or restore. The next implementation gate is coordinated weekly clean backups
with evidence and two verified successful generations. Independent human key
escrow, full synthetic restore and the other validation gates remain open.
[Pilot validation](https://github.com/bpafoshizle/home-kube-setup/issues/73)
precedes the [human cutover decision](https://github.com/bpafoshizle/home-kube-setup/issues/74).

## December 26 attempt — blocked before an application owner

The approved retest verified the existing pilot at **0/0** and selected healthy
ARM64 worker `bletchley002`. In the temporary namespace
`obsidian-scope-b154777075`, the first claim (`vault`, UID
`a61350bc-b69d-4a47-ad5b-0a9bb46dce14`) remained Pending with no bound PV past
the provisioning deadline. No second claim, synthetic Pod, CouchDB instance,
or owner release was created. The dedicated scratch StorageClass has the same
name as the namespace.

The provisioner on `bletchley005` logged that it started the request, but did
not report completion in the checked window. Its worker thread was waiting
inside an NFSv4 access RPC, and the node's kernel journal recorded earlier
`lynott not responding` messages. Both `bletchley005` and `bletchley002` resolved
`lynott` but received `No route to host` connecting to TCP 2049. At that point
the namespace, claim and scratch class were retained because the in-flight
provisioning could still create a directory or PV. No shared provisioner, NAS
configuration or workload changes were made; readback again confirmed **0/0**.

On December 27 the operator reported that the NAS had been accidentally
unplugged. Once reachable again from both workers, the original claim was
found Bound to the expected fresh Synology path. Its exact PVC/PV binding and
the absence of Pods were verified before deleting the scratch claim and waiting
for its PV to disappear. The original scratch namespace and class were then
removed.

## December 27 retest — bounded pass

The fresh test namespace was `obsidian-scope-2f214034c0`. The two scratch PVs
were `pvc-90aedc38-73f6-4391-a875-97e7d50c6418` (vault) and
`pvc-30c4dcbd-71d3-4493-88b8-3f0de9a80eff` (LiveSync state), separate
Synology NFS roots on `lynott`. The ARM64 worker was `bletchley002`.
Disposable CouchDB 3.5.1 used its own pod-local data volume and credentials,
with an authenticated Pod IP and no Service or ingress. Anonymous access was
refused; no NetworkPolicy enforcement was assumed.

- Bootstrap UID `232c3a20-b0b1-4cf5-b828-4a45b1334d2b` verified both mounts
  before writing. Two independently seeded fetch clients matched the note
  bytes before and after a watched edit. The first stop command could not
  invoke `kill` as an executable in this image. Readback verified the same
  Pod and Node process were still running; sending `SIGTERM` with the shell
  builtin then yielded actual container exit **0**. No replacement owner was
  released between those stop attempts.
- The checks Pod inspected the stopped bootstrap state before stamping the
  receipt. The queue parsed with zero entries and the edited note matched
  byte-for-byte. Disposable copies yielded `STATE_PATH_MISSING` for missing,
  wrong-scope and legacy-only state, and `STATE_JSON_INVALID` for a malformed
  active KV file. These exercised the production verifier with copy-path
  substitution. Actual wrapper refusal before child launch was covered
  separately by the local pinned-image smoke test.
- The two guarded application Pods (`23f0cad8-fdd8-43db-b484-fddd716607fb`,
  then `dab797b9-47f3-4378-840a-37d65755e020`) used distinct exact-UID grants
  on the same worker. The first Pod was gone and its worker mounts were
  verified absent before the second Pod took ownership. Both loaded the
  existing scoped state, read the edited note exactly, verified parseable
  state and an empty queue, and exited **0** with the clean guard shutdown
  diagnostic after a deliberate `SIGTERM`. An additional fresh peer fetched
  the exact edited bytes after the same-worker remount.
- Both scratch namespaces/classes, all three scratch PVs across the two
  attempts and the selected worker's scratch mounts were verified absent.
  The selected worker's bounded kernel log had zero matching NFS, iSCSI,
  ext4 or block-I/O error lines from fresh namespace creation through cleanup.
  The original Deployment still read **0/0**.

This passes the bounded LiveSync-only NFS/watcher/guard retest. The stops
were explicit container signals with actual exit readback; this did not
qualify Deployment scale-down orchestration, crash durability, Cortex/iSCSI,
weekly backups or full restore. The next implementation gate is the weekly
clean maintenance/controller workflow and two verified successful generations.
