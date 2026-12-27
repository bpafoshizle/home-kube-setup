# Disposable pilot — session handoff (2026-11-08)

## Weekly backup implementation checkpoint

The [coordinated weekly runner](WEEKLY_BACKUP.md) has local verification.
The next runtime gate is a separately approved synthetic qualification with
both applications and fresh storage: record two complete successful generations,
then verify that a third prunes only the oldest and that a failed run preserves
the two good generations. This checkpoint made no cluster changes or weekly
captures. The original pilot's December 1 hold still governs; independent key
escrow, full synthetic restore and the remaining pilot validation gates are open.

## Latest checkpoint — 2026-12-27

The [isolated LiveSync 1.0.52 retest passed](LIVESYNC_SCOPED_STATE.md#december-27-retest--bounded-pass)
after NAS connectivity was restored. Fresh Synology NFS roots passed exact
fetches, a watched edit, two guarded exit-0 stops across a same-worker remount,
and verified cleanup. The held pilot itself was not restarted and still reads
**0/0**; the December 1 safety boundary below still applies. The next
implementation gate is coordinated weekly clean backups with actual stop,
capture and resume evidence and two verified successful generations.

## Superseding handoff — 2026-12-01

The [execution map](https://github.com/bpafoshizle/home-kube-setup/issues/67)
and [December 1 evidence](https://github.com/bpafoshizle/home-kube-setup/issues/72#issuecomment-7329517296)
supersede all runtime status below and in the published draft PR. The pilot was
scaled to **0/0 at runtime only**; do not apply the historical Helm values.
Both actual container exits were **1**, so there is no clean-stop proof. Retain
the source trees, encrypted capture/key and exact-UID proof/grant unchanged; do
not replay the proof for any other owner.

The Cortex read-only window spanned 24 hours with no matching kernel errors and
verified cleanup, but the final sample count was lost. Fresh isolated ARM64
LiveSync 1.0.52 passed exact fetches, a watched edit, clean stops and restart with
valid scoped JSON. Neither is Kubernetes/NAS durability evidence. See the
[local guard and synthetic retest proposal](LIVESYNC_SCOPED_STATE.md). Do not
repair, restore, restart or release the held pilot, enable writes, rotate
credentials, or connect the real vault without separate approval.

## Superseding continuation — 2026-11-14

Read [fresh safety/publication review](CONTINUATION_REVIEW_2026-11-14.md) first.
The same application UID is now **0/2 Ready**, both containers crash-looping:
Cortex `STORAGE_IO_ERROR`, LiveSync `STATE_JSON_INVALID`. No stop/recovery or
workload mutation was performed. Selected worker still owns the expected
session/mounts; other workers checked idle. Retain active proof unchanged.
The healthy state below is historical, not current availability.

The human approved the Git reconciliation/publication proposal with **“do it”**,
not a workload stop/recovery. The remote PR history was explicitly merged in
`2e31ac2`, preserving the reviewed local tree, then current `origin/main`
(`7f2e4c1`, OpenClaw PR #87) in `ae7d0ab`. OpenClaw matches that main exactly;
PR #86 is preserved too. No rebase/reset/history rewrite or force-push.
This continuation supersedes the unpublished/diverged Git checkpoint below.
Use `git log` and remote/PR readback for the final publication commit containing
this update. Keep PR #85 draft and implementation/map open.

## Resume here

The approved controlled restart is complete: **both applications are running**,
private MCP is available with **read-only Cortex**, and all 100 note contents and
FTS results passed fresh validation. The encrypted capture remains retained.
Do not start from historical bootstrap/release commands or old clean-stop proofs.

- Execution map: [Headless Obsidian vault service](https://github.com/bpafoshizle/home-kube-setup/issues/67).
- Active execution: [Implement and deploy the approved disposable vault pilot](https://github.com/bpafoshizle/home-kube-setup/issues/72).
- Draft implementation PR: [Checkpoint disposable Obsidian pilot](https://github.com/bpafoshizle/home-kube-setup/pull/85).
- Read the map's current handoff pointer and latest execution comments, then
  [incident chronology](STORAGE_INCIDENT_2026-11-01.md),
  [verified capture](RECOVERY_CAPTURE_2026-11-07.md) and
  [backup/recovery boundary](BACKUP_RECOVERY.md) and the newest
  [original-state recovery evidence](ORIGINAL_RECOVERY_2026-11-08.md) and latest
  [application restart evidence/remaining boundary](APPLICATION_RESTART_2026-11-08.md).

## Human approval and completed controlled restart

After being told that controlled same-worker recovery/restart needed separate
approval, the human said **“I approve”**, while asking to save/update the map and
move to a new session because context was full. Record this as approval to proceed
with the **next controlled same-worker recovery/restart step**, not as approval to
start it in that earlier handoff session. In the continuation, the human asked to
resume with fresh checks. After the narrower original-state stage, the human said
**“do it”** to sync reconciliation review and exact-owner restart. Both stages
have now completed; no live-vault cutover or write-enabled Cortex release occurred.

The sole new application UID is recorded below. Do not release another owner from
this proof, edit its ConfigMap/grant to bless a replacement, or infer authorization
to force-reschedule. For future maintenance, positively stop this **current** owner
and collect fresh proof/checks; never fabricate a clean exit for the original
failed owner or use an old recovery proof as normal-maintenance authority.

The approval is **not** live-vault cutover, cross-node failover, force-rescheduling,
arbitrary filesystem repair/reformat, empty-state bootstrap, automatic rollback
restore, stale authorization activation, shared credential rotation, disruptive
hardware testing, or Git history rewriting/force-pushing. Return for clarification
if actual findings require one of those additional scopes.

## Verified operational checkpoint

- **Current application:** Pod `obsidian-pilot-5b9b66d546-dnkxh`, UID
  `84b40d33-68bd-448f-81d9-209720fdb5fa`, `bletchley002`, **2/2 Ready, zero restarts**.
  LiveSync resumed current state; Cortex is **read-only**, 17 read tools, no
  mutation tools. Helm revision **5**, source `maintenanceHold: false`.
- Before startup, RAM-only PouchDB audit proved **218 exact matching local/remote
  user-document revisions**, no tombstones/conflicts, empty queue and **100 exact
  physical note contents/paths/sizes** matching local DB chunks. One byte-identical
  mtime drift was explicitly reviewed. Init then rechecked exact source hashes,
  normal owner guard, original pinned SQLite and empty OAuth state after independent
  actual device/mount/other-worker proof. No sync/auth rollback or empty bootstrap.
- Service uses `accessHold: true`: only this exact validated Pod was labeled
  `home-kube/access-approved: true` after internal auth/API/index validation.
  Scheduling gate remains on every new template. `recoveryProofConfigMap` is
  `controlled-restart-e5524ad35a2a`; retain this active projection. It rejects
  stale/wrong UIDs, and future Pods receive no access label automatically.
  Transaction lease removed; temporary audit objects/port-forwards removed.
- **2026-11-08:** read-only artifact helper authenticated the unchanged capture and
  checked RAM-only DB copies with pinned Cortex SQLite **3.53.4**. Original-state
  helper UID `9d02bb32-7ce8-4ca1-b01b-18ae868ec74d` then completed on `bletchley002`
  under transaction `original-recovery-e5c33b3f-d816-4ca4-83b4-59acab3d3b7c`.
  Normal writable ext4 mount permitted journal recovery; all three logical source
  trees still matched the capture before original DB opens. Original index/auth
  integrity/foreign-key/WAL TRUNCATE/reopen checks passed on **3.53.4**, all five
  OAuth tables empty; vault/LiveSync trees unchanged at that stage. No reset,
  filesystem repair command, restore or credential rotation. Exact helper
  objects/lease removed after exit 0; workers were idle before restart. This is not a clean
  stop proof for the original failed owner or runnable application restore.
- Namespace/release `obsidian-pilot`; Deployment **1/1**. Do not blindly use
  historical Helm release values, `--reuse-values` or old bootstrap/release tools.
- Selected worker `bletchley002` now legitimately owns the exact LUN/session/mounts;
  other three workers freshly verified idle. All-worker no-session helpers are
  **offline-only** and must refuse while this owner runs. Post-restart kernel
  categories showed no new ext4/block-I/O/iSCSI errors in the inspected window;
  this is not transport root-cause resolution or crash-durability proof.
- Cortex: static Retain 5 GiB iSCSI LUN 1, target
  `iqn.2000-01.com.synology:lynott.obsidian-pilot-cortex`, portal
  `192.168.0.43:3260`; serial/LUN UUID
  `9a583351-01a2-45f5-abed-b38a476594dd`, ext4 UUID
  `256f8624-4e9c-45eb-95de-9103c3c955fe`.
- Original Cortex PV options restored to `nosuid,nodev,noexec` only **after** the
  read-only capture Pod was gone and sessions/mounts were released. A normal
  write-enabled original-state recovery mount has now completed separately;
  source PV options remained `nosuid,nodev,noexec` throughout that stage.
- Failure: mounted Cortex files returned EIO after an iSCSI interruption; root
  cause still unknown. DSM later reported Healthy/Ready. Unmounted `e2fsck -f -n`
  exited 0 with journal replay skipped. Both DBs' main/WAL/SHM copies passed
  integrity/foreign-key checks in unswapped RAM on SQLite 3.45.1 historically;
  fresh capture-copy and original-state checks now passed on pinned **3.53.4**.
  This is still not full application-consistency, convergence or durability acceptance.
- Private application endpoint remains
  `https://obsidian-pilot.tail55ae3f.ts.net/mcp`: fresh real HTTPS health **200**,
  missing/wrong bearer **401**, current bearer session, **100 exact API reads**
  matching preflight aggregate content hash and **100-note FTS** passed. Initial
  endpoint health refusal was withdrawn, then bounded routing propagation and all
  checks passed; no TLS bypass. No new public exposure. Runtime read-only sync
  snapshot: queue zero, remote 100 main notes/218 user docs, zero conflicts,
  encrypted leaf payloads. No human Obsidian onboarding/cutover occurred.

## Recovery artifact and keys — never print values

- Separate Bound/Retain NFS PVC `obsidian-pilot/recovery-captures`, UID
  `3d064d65-9769-4344-b5f7-52d84bb865e0`, PV
  `pvc-3d064d65-9769-4344-b5f7-52d84bb865e0`.
- NAS root:
  `lynott:/volume1/kubedata1/obsidian-pilot-recovery-captures-pvc-3d064d65-9769-4344-b5f7-52d84bb865e0`.
- Below that root:
  `recovery/backup-1794071361726-974ddee9-2495-4e99-97f0-2d7603df928d/bundle.enc`.
- Transaction `crash-recovery-55282197-7765-4269-906f-c34124d350f7`;
  **131 files / 4547349 plaintext bytes / 100 visible synthetic notes**.
  Logical inventory SHA-256
  `75a10e47166df98f38e8070b2af21ca0cdffe9b4c6fea2af054d443f1f360f9c`.
- Authenticated decryption, RAM-only extraction and source tree hashes matched
  before publication. Sources unchanged. It is a **logical crash-consistent
  recovery capture**, not a raw ext4-journal/LUN image, clean weekly backup or
  runnable application restore proof. Do not automatically activate old sync/auth
  state or replay grants from archived configuration.
- Ignored/protected local raw 32-byte key:
  `sensitive/obsidian-pilot/recovery-key.bin` (0600 under 0700). Private local
  `recovery-key.README.md` has instructions. Immutable Secret
  `recovery-capture-key` is a verified matching second copy. **Human password
  manager/offline escrow is unverified.** Never paste/export values in chat,
  argv, logs, Git or tracker comments. Same-NAS data does not cover NAS loss.
- Capture Job/Pod, exact grants/ConfigMap, transaction lease and plaintext
  `recovery-capture-material` Secret were removed. The retained artifact, key
  Secret and local protected files remain. Ordinary application Secrets unchanged.

## Repository/publication checkpoint

Repository: `/Users/bpafoshizle/github/local/home-kube-setup`.
Branch: `feat/obsidian-pilot-checkpoint`; inspect `git status`/`git log` afresh.

Code checkpoints saved locally:

- `2db7be0`: pilot implementation checkpoint (rebased equivalent of earlier PR code).
- `82125cd`: encrypted archive core and incident hold.
- `26c9ef0`: guarded offline filesystem/state diagnostics.
- `391db54`: real encrypted crash capture, verification, cleanup and evidence.
- `2464f98`: verified original-state SQLite recovery and offline checkpoint.
- This handoff is saved by a later local commit; see `git log` for its hash.
- The 2026-11-08 recovery helpers/tests/evidence and updated handoff are saved by
  a further local checkpoint; see `git log`. Fetch/readback still shows draft PR
  head `01ba257`; no publication or history reconciliation has been performed.

The local branch was rewritten on top of `main` commit `904ece2`; the fetched PR
branch still points to `01ba257` and contains the older history. Therefore **the
latest diagnostics/capture/recovery source is not on PR #85 yet**, although execution/PR
comments publish the evidence. No reset/rebase/merge/force-push was performed to
hide that divergence. First review patch equivalence and choose an explicitly
approved publication method that preserves main/user work. Do not merge the stale
PR merely because the local capture succeeded.

The OpenClaw keyring/memory change is already merged in
[PR #86](https://github.com/bpafoshizle/home-kube-setup/pull/86), commit `904ece2`.
It does not need another merge; preserve it during branch reconciliation.

Pre-existing untracked `CONTEXT.md`, headless/NAS research notes and `skills/`
remain untouched and excluded. Do not `git add .`, `git clean`, reset, overwrite
or discard them. Sensitive files remain ignored. New sessions must use this same
checkout to retain local commits and protected ignored recovery material unless
that material is deliberately transferred securely.

Latest completed local checks: **113 Node + 61 Python tests (174)**, Helm lint,
syntax/whitespace and targeted credential/key scans. Capture code after runtime
qualification also has locally tested preparation-phase hardening; do not claim
that later hardening was already exercised by the completed capture.

## Access caveats and outstanding work

The Mac can reach the API directly at the latest continuation; no tunnel was
needed. During capture it could reach worker/NAS but not the API directly. Worker
bletchley002 could reach `192.168.0.84:6443`; a temporary **loopback-only** SSH
tunnel retained Kubernetes TLS peer verification (`192.168.0.84`). It was closed;
no kubeconfig or routes changed. Re-establish only if needed; do not bypass TLS,
expose a port publicly or assume an old forwarding process is still available.
Use context `kubernetes-admin@kubernetes`. Browser work requires browser-harness;
DSM session/certificate trust may need human renewal, never bypass warnings.

To re-enable writes, deliberately plan a clean stop, new proof ConfigMap, exact new
owner and access validation. The active recovery-init chart refuses write-enabled
Cortex; do not simply flip its flag or reuse the active UID's proof. Read-only
restart success does not complete the previous synthetic-write operation gates.

Remaining acceptance includes coordinated clean weekly
backup scheduling/controller/two-success retention, secure key escrow, full
synthetic application restore, meaningful sync/index health, resources/peak
sizing, watcher/recovery/boundary and unlisted-initiator checks, and human-only
Mac/iPhone attachment/incoming/conflict/Mac-closed behavior. Keep the execution
ticket, map and draft PR open until their actual scopes have appropriate evidence;
merging code is not pilot acceptance or cutover approval.
