# Controlled same-worker application restart — 2026-11-08

## Plan and authorization

Continuation of the saved controlled-recovery approval, reconfirmed by “do it”
after the original-state recovery checkpoint. No live-vault cutover, cross-node
transfer, force scheduling, reset/restore, credential rotation or Git publication.

1. Fresh exact local/remote user-document revision/tombstone/conflict inventory
   comparison, using a full read-only remote feed and a **RAM-only** PouchDB copy.
   Original NFS roots read-only; no daemon/replication. Require empty event queue,
   parseable reconciliation state and matching current scoped credentials.
2. Compare all 100 physical note paths, byte sizes and **exact content** with local
   DB chunks, including inline Eden chunks. Only byte-identical mtime drift may
   pass deliberate startup reconciliation; missing/deleted/conflicted/content-
   changed notes refuse. Recheck source tree hashes unchanged. Save a protected
   fresh proof including aggregate note/source hashes; never raw contents.
3. Acquire a new exceptional transaction. Explicit local chart/values, no
   `--reuse-values`: initially maintenance-held zero, Cortex read-only, Service
   access held by a label absent from all new Pods. Existing private Ingress
   unchanged; no new public exposure/controller or additional LUN.
4. Scale under UID/resourceVersion tests to create exactly one new gated Pod on
   the same healthy `bletchley002`. Fresh all-worker no-session/no-pilot-mount and
   sole-consumer checks before a new exact application grant and scheduling gate
   release. Never claim original failed-owner clean shutdown.
5. Recovery-only init waits for independent exact mounted device/serial/LUN/ext4
   UUID/capacity proof and other-worker idle checks. Recheck both reconciled NFS
   trees before apps start, normal guard, original pinned SQLite integrity and
   empty OAuth tables. Refusal holds init without automatic reattempts.
6. Require both actual applications Ready, zero restarts, then validate through a
   **loopback-only Pod port-forward** while Service remains held: health,
   missing/wrong bearer rejection, current bearer session/tool discovery,
   read-only mutation-tool absence, all 100 exact API note-content hashes versus
   preflight and fresh full-text search. No note mutations in this recovery stage.
7. Only after those checks, label the **exact validated Pod UID** for Service
   routing and check real private HTTPS/auth behavior. Set source maintenance hold
   false with an explicit Helm upgrade whose Pod template is verified identical;
   no second Pod or automatic owner release. Keep per-Pod endpoint gate and
   Cortex read-only. Exact init proof ConfigMap remains referenced, with stale
   UID rejected for future replacements. Remove only the completed transaction
   lease after readback.

## Read-only audit findings/refusals

- First two audits refused before replication on an overstrict cross-endpoint
  opaque CouchDB sequence comparison. Independent loopback-only remote metadata
  check showed database-info stable, `_changes` pending zero, 218 full rows, no
  tombstones, equivalent numeric positions but different opaque encodings. Fixed
  policy compares database-info with itself around a complete feed; it never
  parses or equates sequence tokens from different endpoints. Full local/remote
  revision equality remains mandatory. Failed audit objects were positively
  terminated and UID-cleaned before any new transaction.
- Next audits proved exact local/remote revision equality but refused on one
  physical mtime discrepancy (about 790478 ms). All 100 paths/sizes matched.
  Expanded the audit to compare exact content from local chunks: **all 100 bytestrings
  matched**. One byte-identical timestamp drift is now an explicit reviewed case,
  not a content-change exception. Conflict/deletion/content mismatches still refuse.
- Successful read-only audit UID `7271d7fc-8e0d-4702-983b-e752291ff59c`:
  **218 matching current user documents, no tombstones/conflicts, empty queue,
  100 exact note content/path/size matches**, one metadata-only mtime drift;
  current settings/credentials match; original trees unchanged. Aggregate revision
  SHA-256 `3456e0e81689286520ff647dd69c253f5d59b7c500fad256db473baa74a64eff`.
  Helper/lease cleaned and all workers idle. A final fresh audit will seal source
  and note inventory hashes immediately before controlled application release.

## Execution result

**Controlled restart completed; private read-only Cortex service online.**

- Final preflight UID `9de45d8d-1af5-4f8d-a503-66f80df9ba9f`: same successful
  revision/content/queue/credential checks, then helper/lease cleanup. Protected
  local proof sealed aggregate source/note hashes; no note plaintext exported.
  Note-content inventory SHA-256
  `c24941d5443e9eb0451aa8388dbb65fe7b31590afeec224dbe3dae46a5c57b87`.
- Exceptional transaction/proof ConfigMap `controlled-restart-e5524ad35a2a`;
  new **sole application Pod** `obsidian-pilot-5b9b66d546-dnkxh`, UID
  **`84b40d33-68bd-448f-81d9-209720fdb5fa`**, `bletchley002`.
  UID/resourceVersion-tested exact pre-mount release; independent exact mounted
  identity/other-worker-idle proof and pre-init source hashes passed. Init verified
  normal owner guard, pinned original SQLite checks and empty OAuth tables before
  either application started. No archived auth/grant or rollback state activated.
- Both applications **2/2 Ready, zero restarts**; LiveSync resumed current state,
  Cortex **read-only**, mutation tools absent (**17 read tools**). No note mutation
  or synthetic-write test in this restart stage. Original failed-owner clean-stop
  proof remains absent and was never used as normal-maintenance evidence.
- Internal loopback-only Pod port-forward: health 200, missing/wrong bearer 401,
  current bearer session/tool discovery, **100 exact API note-content hashes**
  matching preflight and **all 100 FTS-indexed**. Port-forward closed afterward.
- First external health/routing check refused and exact endpoint label was removed;
  nothing counted as success. Subsequent verification allowed only bounded 502/503
  routing propagation before requiring health 200 (no TLS bypass or auth relaxation).
  After the exact Pod label was reapplied, real private HTTPS passed **health 200,
  missing/wrong bearer 401, current bearer, 100 exact reads and 100-note FTS** at
  `https://obsidian-pilot.tail55ae3f.ts.net/mcp`. No public endpoint introduced.
- Helm revision **5**, deployed. Source `maintenanceHold: false`; the final explicit
  Helm upgrade was proved to have an identical Pod template, and the **same UID**
  remained running. `accessHold: true` keeps the per-Pod Service selector; only
  this validated UID carries `home-kube/access-approved: true`. Future Pods inherit
  neither this label nor authorization. Scheduling gate remains in the template.
- Transaction lease removed. Active proof ConfigMap intentionally retained because
  the Deployment references it; do not remove it or mutate it to bless another
  UID. Future recovery requires a new proof/grant and clean-stop/ownership checks.
- Post-release independent readback: only the exact selected worker mounted the
  exact LUN/device; other workers idle. Worker kernel categories since this release:
  **zero ext4 error, block-I/O error or iSCSI transport-error lines** observed.
  This limited observation window is not root-cause resolution or durability proof.
- Instantaneous usage Cortex 76m/101 MiB and LiveSync 12m/87 MiB; **not peak sizing**.
- Live runtime read-only sync snapshot (without opening live PouchDB): queue zero,
  remote 100 main notes/218 user docs, no conflicts, all leaf payloads encrypted.
- **113 Node + 61 Python tests (174)**, Helm lint, syntax/whitespace and targeted
  private credential/key scans passed. Added regression tests cover incomplete or
  changing remote inventories, opaque sequence encodings, conflict/deletion/revision
  mismatches, same-size content changes versus byte-identical mtime drift, recovery
  init/endpoint gating and identical-template unhold. Recovery-mode chart flag
  validation was tightened after the successful run; it renders the same deployed
  manifest for current values, not a second application rollout.

## Remaining boundary

This is recovered **read-only agent access with running synchronization**, not
pilot acceptance, write-enabled access, a runnable restore drill or live-vault
cutover. To re-enable writes, deliberately plan a clean stop and new exact owner,
fresh proof ConfigMap and access validation; the recovery chart deliberately
refuses write-enabled Cortex while its recovery-only init mode is selected.
Do not merely change the flag or replay this Pod's proof/grant.

Weekly coordinated backups/controller/two-success retention, independent human key
escrow, full synthetic application restore, meaningful ongoing sync/watcher/health
and resource qualification, remaining storage/boundary and human device tests stay
open. No Git push/history rewrite, shared credential change or unrelated work edit.
