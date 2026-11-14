# Continuation safety and publication review — 2026-11-14

## Current live state supersedes the healthy restart checkpoint

Read-only checks around 18:19–18:24 UTC found the **same** application Pod
`obsidian-pilot-5b9b66d546-dnkxh`, UID
`84b40d33-68bd-448f-81d9-209720fdb5fa`, on `bletchley002`, now **0/2 Ready**.
Cortex had 474 restarts and LiveSync 464; both were in `CrashLoopBackOff`.
These counts are observations, not fixed current totals. Latest observed exits
were code 1, reason Error. Bounded current/previous logs contained only:

- Cortex: `PILOT_GUARD_START_REFUSED`, `STORAGE_IO_ERROR`.
- LiveSync: `PILOT_GUARD_START_REFUSED`, `STATE_JSON_INVALID`.

No raw application state, exception text, notes or credentials were printed.
The JSON signal does not identify the affected file or authorize replacing it.
The storage signal is not yet a fresh bounded file-read diagnosis.

All five nodes were Ready. Deployment desired replicas remained 1, ready 0.
Helm remained deployed revision 5, `maintenanceHold: false`, `accessHold: true`,
Cortex read-only. The Pod retained its access label, but its EndpointSlice
endpoint was **not ready**. No fresh HTTPS/auth/content success is claimed.
The 2026-11-08 100-read/FTS checks remain historical.

The Deployment still references `controlled-restart-e5524ad35a2a`; both its
proof and `obsidian-pilot-owner` grant still bind to the same UID/node.
Retain this ConfigMap unchanged. New templates retain their scheduling gate.
No new owner, gate release, label change or Helm update was performed.

All four claims remained Bound and all their PVs Retain; Cortex PV options
remained `nosuid,nodev,noexec`. No maintenance lease or CronJob existed.
Historical completed/failed bootstrap Jobs/Pods remain; they were not deleted
or treated as running consumers.

## Worker/storage observations

The selected worker legitimately retained one session for the expected target,
the exact 5 GiB Cortex serial/LUN/ext4 UUID, an ext4 global mount and the expected
Pod-UID mount, both writable. The three other workers independently passed
stable-IQN/no-session/no-pilot-mount checks. The offline-only all-worker idle
helper was **not** run against the selected running owner.

Bounded kernel-category counting since `2026-11-08T02:45:30Z` found 7 ext4
error/warning-category lines, 21 block-I/O-category lines and 83 iSCSI
transport-error-category lines in retained logs. Categories can overlap and are
not event counts, an exhaustive audit, or root-cause proof. Raw lines withheld.
No session login/logout, remount, filesystem check/repair or state-file open ran.

Direct Mac API routing failed with “no route to host.” Read-only API checks used
a temporary loopback-only SSH tunnel through `bletchley002`, retaining the
kubeconfig CA and TLS peer name `192.168.0.84`. Each tunnel was closed after use;
no kubeconfig or route was changed. An initial local SSH control-socket pathname
was too long and refused before forwarding; a shorter pathname worked.

## Initial Git patch equivalence and publication proposal

The proposal/checkpoint below predates the human's subsequent approval.
See the execution update at the end for the approved local merges.

Fresh fetch:

- Local branch/HEAD: `feat/obsidian-pilot-checkpoint`, `652e2a8`,
  ahead 8 / behind 3 relative to its remote.
- Draft PR #85 still points to `01ba257`; latest recovery/restart code is local.
- `origin/main` is now `7f2e4c1` (merged OpenClaw PR #87), beyond `904ece2`
  (merged OpenClaw PR #86). Local `main` still points to `904ece2`.
- `git range-diff` confirms `061f820` = `2db7be0` and
  `01ba257` = `82125cd`. The old standalone `33ce381` OpenClaw forwarding
  patch is already included in #86. Local HEAD's OpenClaw/deploy paths exactly
  match `904ece2`; publication must also preserve #87.

**Recommended, subject to human agreement:** retain both histories and PR #85.

1. Re-fetch/recheck the exact tips and preserve unrelated/ignored files.
2. Explicitly merge the remote PR history into the local branch. Read-only
   `git merge-tree --write-tree` simulation found ten add/add conflicts, with
   **no changes outside those conflicts**. Resolve only those files to their
   reviewed local versions, not a blanket “ours” strategy. The resulting tree
   should equal the pre-merge local tree, retaining all newer implementation.
3. Explicitly merge current `origin/main`. Simulation against current HEAD is
   conflict-free and changes only the two OpenClaw values files to retain #87
   (timeouts 1800; Citepulse request 1 GiB), preserving #86 as well.
4. Validate the final tree against that expected combination, re-run tests,
   Helm lint/render, whitespace and private credential/key scans, and inspect
   the PR diff for unrelated changes. Include the reviewed continuation docs.
5. Push normally to the existing PR branch only after proving the fetched
   remote tip is an ancestor. A remote advance requires re-review, never force.
   Refresh stale PR title/body and map handoff; leave PR draft and issues open.

The ten conflict paths are the two `docs/kube/OBSIDIAN_PILOT_{PREFLIGHT,STORAGE}.md`
files and, under `kube/obsidian-pilot/`, `BACKUP_RECOVERY.md`, `README.md`,
`STORAGE_INCIDENT_2026-11-01.md`, `backup-archive.mjs`,
`backup-archive.test.mjs`, `chart/templates/service.yaml`, `chart/values.yaml`,
and `pilot-values.yaml`.

Simulation wrote only Git tree objects, not a merge commit, index or working-tree
resolution. No actual merge, rebase, reset, cherry-pick, push or PR merge ran.
An alternative new publication branch/PR can avoid duplicate-history merges,
but would need an agreed disposition for #85; it is not silently substituted.

## Next gate and authorization boundary

The active claimed frontier remains [Implement and deploy the approved
disposable vault pilot](https://github.com/bpafoshizle/home-kube-setup/issues/72).
Validation #73 is blocked by it, and cutover decision #74 is blocked by #73.

The next implementation gate remains the **coordinated clean weekly backup
controller/evidence collector and two-success retention**, with fresh actual
clean exits, a single transaction, same-healthy-worker exact-UID releases,
complete encrypted state capture and verified durable publication before pruning.
The existing archive core/pure release policy and exceptional recovery capture
do not satisfy this gate. Human independent key escrow and full synthetic
application restore remain separate acceptance gates, alongside health/watchers,
peak resources, storage/boundaries/unlisted initiators and human device tests.

**New live blocker:** recurrent guard failures must be triaged before runtime
backup/restart qualification. Propose a separately reviewed orderly exact-owner
stop/hold and positive exit observation, then offline diagnosis of the storage
and malformed-state signals while retaining the capture/key. Do not assume
clean stop will pass or infer repair/restart permission from a missing Pod.
No such stop was executed in this review.

No automatic write enablement, owner replacement, restore/reset, cross-node
recovery, credential rotation or live-vault cutover. Local synthetic controller
development can be scoped independently, but is not live qualification.

## Local validation

Fresh rerun: **113 Node + 61 Python tests (174)**, Helm lint and tracked-diff
whitespace checks passed. No implementation code changed in this review.
Protected local recovery-key metadata remains 32 bytes, 0600 under 0700,
ignored and untracked; contents were not read or printed for this metadata check.
Pre-existing unrelated untracked files remain untouched. At the initial review,
continuation evidence and pointer changes were local/uncommitted.

## Approved publication execution

The human replied **“do it”** to the Git reconciliation/publication proposal.
This is not authorization for the separately scoped stop/recovery.

- Fresh fetch confirmed unchanged remote tips `01ba257` and `7f2e4c1`.
- `f3b8b65` committed only the four reviewed continuation documentation paths.
- `2e31ac2` explicitly merged the remote PR history, resolving exactly the ten
  expected add/add paths to reviewed local blobs. Index/worktree tree equality
  with the pre-merge local HEAD was verified before commit.
- `ae7d0ab` explicitly merged current `origin/main`. The combined tree matched
  the simulated merge exactly, with only #87's two OpenClaw values-file changes;
  OpenClaw/deploy paths match current main, preserving #86 and #87.
- Fresh **113 Node + 61 Python tests (174)**, Helm lint/render and PR-diff
  whitespace checks passed after both merges. Rendering retains the scheduling
  gate, per-Pod endpoint selector and unchanged active proof reference.
- The final publication checkpoint includes this execution update. Check normal
  push/PR remote readback rather than assuming local commit means publication.
  Keep PR #85 draft, and implementation/map open.

The targeted outgoing-blob/staged-document scan passed for known private
credential/key bytes and encodings plus common credential patterns. Protected
file permissions and ignored/untracked status also passed. This is not a
comprehensive secret-scanner guarantee. Before a normal push, recheck both remote
tips, verify the remote PR tip is an ancestor, and inspect the final diff.
No application code, workload, proof, credential or unrelated untracked file was
changed during publication. Recurrent failure diagnosis remains a separate scope.
