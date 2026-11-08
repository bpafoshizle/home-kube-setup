# Disposable pilot — session handoff (2026-11-07)

## Resume here

This is a safe session boundary: the encrypted recovery capture is verified,
capture objects/sessions are cleaned up, and the application is **offline**.
Do not start from historical bootstrap/release commands or old clean-stop proofs.

- Execution map: [Headless Obsidian vault service](https://github.com/bpafoshizle/home-kube-setup/issues/67).
- Active execution: [Implement and deploy the approved disposable vault pilot](https://github.com/bpafoshizle/home-kube-setup/issues/72).
- Draft implementation PR: [Checkpoint disposable Obsidian pilot](https://github.com/bpafoshizle/home-kube-setup/pull/85).
- Read the map's current handoff pointer and latest execution comments, then
  [incident chronology](STORAGE_INCIDENT_2026-11-01.md),
  [verified capture](RECOVERY_CAPTURE_2026-11-07.md) and
  [backup/recovery boundary](BACKUP_RECOVERY.md).

## New human approval — execution deferred to next session

After being told that controlled same-worker recovery/restart needed separate
approval, the human said **“I approve”**, while asking to save/update the map and
move to a new session because context was full. Record this as approval to proceed
with the **next controlled same-worker recovery/restart step**, not as approval to
start it in this handoff session. No restart has occurred.

Before acting, make a fresh recovery plan from current evidence: verify the
artifact/key, cluster/worker/owner/storage state, review original-state journal/WAL
recovery, synchronization reconciliation and authentication boundaries, and release
only one new exact Pod UID on the same healthy worker. Do not fabricate a clean
exit for the original failed owner or silently use normal maintenance automation
to bypass the exceptional recovery hold.

The approval is **not** live-vault cutover, cross-node failover, force-rescheduling,
arbitrary filesystem repair/reformat, empty-state bootstrap, automatic rollback
restore, stale authorization activation, shared credential rotation, disruptive
hardware testing, or Git history rewriting/force-pushing. Return for clarification
if actual findings require one of those additional scopes.

## Verified operational checkpoint

- Namespace/release `obsidian-pilot`; Deployment last verified **0/0**. Source
  `pilot-values.yaml` has `maintenanceHold: true`; the application pre-mount
  scheduling gate remains. No current application owner was released. Do not
  blindly use historical Helm release values or `--reuse-values` to resume.
- Selected worker remains `bletchley002`; all four workers last verified with
  stable distinct IQNs, no iSCSI sessions and no pilot mounts after capture.
  These are historical checks, not reusable release permission.
- Cortex: static Retain 5 GiB iSCSI LUN 1, target
  `iqn.2000-01.com.synology:lynott.obsidian-pilot-cortex`, portal
  `192.168.0.43:3260`; serial/LUN UUID
  `9a583351-01a2-45f5-abed-b38a476594dd`, ext4 UUID
  `256f8624-4e9c-45eb-95de-9103c3c955fe`.
- Original Cortex PV options restored to `nosuid,nodev,noexec` only **after** the
  read-only capture Pod was gone and sessions/mounts were released. No journal
  replay or write-enabled recovery mount was performed.
- Failure: mounted Cortex files returned EIO after an iSCSI interruption; root
  cause still unknown. DSM later reported Healthy/Ready. Unmounted `e2fsck -f -n`
  exited 0 with journal replay skipped. Both DBs' main/WAL/SHM copies passed
  integrity/foreign-key checks in unswapped RAM on SQLite 3.45.1. This is not the
  pinned Cortex 3.53.4 runtime or full application-consistency acceptance.
- Private application endpoint remains
  `https://obsidian-pilot.tail55ae3f.ts.net/mcp`, but the app is offline. Earlier
  HTTPS/bearer/OpenCode/100-note operation evidence is historical, not current
  availability. No human Obsidian client-vault onboarding/cutover occurred.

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
- This handoff is saved by a later local commit; see `git log` for its hash.

The local branch was rewritten on top of `main` commit `904ece2`; the fetched PR
branch still points to `01ba257` and contains the older history. Therefore **the
latest diagnostics/capture source is not on PR #85 yet**, although execution/PR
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

Latest completed local checks: **86 Node + 48 Python tests (134)**, Helm lint,
syntax/whitespace and targeted credential/key scans. Capture code after runtime
qualification also has locally tested preparation-phase hardening; do not claim
that later hardening was already exercised by the completed capture.

## Access caveats and outstanding work

The Mac could reach worker/NAS but not the API directly during capture. Worker
bletchley002 could reach `192.168.0.84:6443`; a temporary **loopback-only** SSH
tunnel retained Kubernetes TLS peer verification (`192.168.0.84`). It was closed;
no kubeconfig or routes changed. Re-establish only if needed; do not bypass TLS,
expose a port publicly or assume an old forwarding process is still available.
Use context `kubernetes-admin@kubernetes`. Browser work requires browser-harness;
DSM session/certificate trust may need human renewal, never bypass warnings.

After controlled recovery, remaining acceptance includes coordinated clean weekly
backup scheduling/controller/two-success retention, secure key escrow, full
synthetic application restore, meaningful sync/index health, resources/peak
sizing, watcher/recovery/boundary and unlisted-initiator checks, and human-only
Mac/iPhone attachment/incoming/conflict/Mac-closed behavior. Keep the execution
ticket, map and draft PR open until their actual scopes have appropriate evidence;
merging code is not pilot acceptance or cutover approval.
