# Verified exceptional recovery capture — 2026-11-07

**Historical capture boundary:** at capture time, no repair, write-enabled
recovery mount, application restart, owner transfer, credential rotation or
live-vault cutover was authorized by the capture approval. The later separately
approved [original-state recovery stage](ORIGINAL_RECOVERY_2026-11-08.md) and
[controlled application restart](APPLICATION_RESTART_2026-11-08.md) have now passed;
both applications run, with private read-only Cortex access. Capture approval alone
did not authorize those later stages.
The human explicitly approved an encrypted Synology recovery capture before any
write-enabled restart. This is a logical **crash-consistent** capture, not an
orderly application backup, a raw LUN/journal image, a weekly successful backup or
proof that every acknowledged write survived the original interruption.

## Artifact and independent key recovery

| Item | Verified value |
| --- | --- |
| Destination PVC | `obsidian-pilot/recovery-captures`, Bound, 1 GiB request (not a NAS quota/reservation) |
| Destination PV | `pvc-3d064d65-9769-4344-b5f7-52d84bb865e0`, **Retain** |
| NAS root | `lynott:/volume1/kubedata1/obsidian-pilot-recovery-captures-pvc-3d064d65-9769-4344-b5f7-52d84bb865e0` |
| Artifact below NAS root | `recovery/backup-1794071361726-974ddee9-2495-4e99-97f0-2d7603df928d/bundle.enc` |
| Transaction | `crash-recovery-55282197-7765-4269-906f-c34124d350f7` |
| Capture Pod UID | `54b2134a-57f0-41d3-8db5-45cfb794345b`, selected worker `bletchley002` |
| Files / plaintext bytes | **131 / 4547349** |
| Visible synthetic notes | **100** |
| Logical inventory SHA-256 | `75a10e47166df98f38e8070b2af21ca0cdffe9b4c6fea2af054d443f1f360f9c` |

The archive and receipt remain on separate Synology storage, outside the working
roots. As agreed, keeping data on the same NAS does **not** provide NAS-loss
recovery; an independent key is not an independent data backup.
No additional LUN, controller, CNI/policy enforcer, Service or Ingress was
created. All files under the working vault, LiveSync and Cortex roots were
captured, including hidden files, settings/runtime JSON, LevelDB, the queue and
SQLite main/WAL/SHM files. An encrypted configuration bundle includes dedicated
pilot credentials (not shared CouchDB administrator credentials), actual resource
identities, capture classification/mount proof and decoder source.

A fresh random 32-byte AES-256-GCM key is protected in ignored local
`sensitive/obsidian-pilot/recovery-key.bin` (0600 under the existing 0700 directory),
**outside the NAS**, plus immutable Kubernetes Secret `recovery-capture-key`.
Private byte comparison verified those copies match. Protected local
`recovery-key.README.md` contains recovery instructions, not the key. Values never
entered agent-authored argv, output, Git or tracker comments. Human password
manager/offline key escrow is **not attested** and remains a secure-recovery gate;
do not assume a lost/inaccessible key can be regenerated.

## Capture, verification and cleanup evidence

1. Fresh cluster and all-four-worker checks established replicas zero, the
   application pre-mount gate retained, healthy same selected worker, no active
   consumer/session/pilot mount and exact bound Retain source identities. This
   does not reinterpret the failed original stop as a successful clean shutdown.
2. A unique exceptional transaction lease and exact-UID scheduling gate protected
   the one-off Job. The existing Cortex PV's mount options were temporarily
   resourceVersion-tested to `ro,noload,nosuid,nodev,noexec` **before scheduling**.
   All three source claims and container mounts were read-only; no fsGroup-driven
   source permission change was requested. The application owner grant was never
   reused or changed.
3. The initializer waited for independent worker-side proof of exact SCSI
   serial/LUN UUID/ext4 UUID, 5 GiB capacity, read-only/no-recovery mounts and no
   sessions on other workers. Proof was bound to this Pod UID/node/transaction.
4. The final helper ran as UID/GID 1000, all capabilities dropped, no API token,
   read-only container root and only a private memory workspace. Group 0 access
   was limited to 0440 projected recovery Secrets; local key files remain 0600.
5. Root independently verified that the protected ext4 `lost+found` was empty.
   Only that exact directory was recorded without unprivileged child traversal,
   with exact owner/inode/device/mode/link/size/nanosecond timestamps rechecked
   before and after. No arbitrary inaccessible directory or application file was
   skipped. The attestation is sealed in the recovery configuration. The normal
   orderly-backup API does not accept this exceptional traversal override.
6. The source settings matched the dedicated recovery credentials privately;
   configured identity/required-state and observed-queue checks passed. Source
   tree hashes were computed before capture. The codec streamed compressed bytes
   through AES-256-GCM directly to a private incomplete NAS generation; no
   unencrypted archive or durable worker-local application state was staged.
7. **Before publication**, complete ciphertext authentication, logical inventory
   verification and independent RAM-only extraction/tree hashing matched all four
   source roots exactly. Source hashes remained unchanged. The memory workspace
   was verified tmpfs with no active swap. Plaintext verification copies were
   removed. The encrypted files/receipt and generation directories were synced
   and published atomically. No recovery generation was pruned or counted weekly.
8. Both actual capture/init containers reported exit 0. The completed capture Job
   and Pod were removed with UID preconditions; all four workers again passed
   no-session/no-pilot-mount checks. Only then were the source PV's original
   `nosuid,nodev,noexec` options restored. The exact capture ConfigMap/grants,
   transaction lease and plaintext recovery-material Secret were removed. The
   independent key Secret and retained destination remain. Fresh API readback
   confirmed application **0/0**, original source options and successful cleanup.

The Mac temporarily could not route to the API although the worker could. A
loopback-only SSH tunnel was used with Kubernetes TLS/peer-name verification
retained; no kubeconfig, public endpoint or network route changed. **The tunnel
was closed after cleanup verification.** This is not a diagnosed cause of the
original iSCSI interruption.

## Refused attempts retained as failures

- Preparation initially refused because the API omitted the default-false iSCSI
  `readOnly` field. No source mount or Job existed at that point. The fix handles
  the documented false default; regression tests retain read-only mount checks.
  A narrowly identified continuation of the same preparation/lease was allowed
  only before any Job/plan/source-mount change, never as an active Job retry.
  Subsequent hardening also binds preparation-only continuation to a persisted
  lease phase; a mount-armed transaction cannot resume as preparation even if
  somebody later removes its Job/ConfigMap. This hardening is locally tested,
  not a claim that the earlier lease already carried that additional annotation.
- The first source-read-only capture Job initialized the separate destination but
  refused before archiving on projected-key **EACCES**. Configured capabilities
  did not make that key readable to the non-root process. A bounded read-only
  NFS/key/RAM diagnostic confirmed the exact failure without printing values.
  **No archive was published by that attempt.**
- That failed Job's actual terminated containers, cleanup and all-worker release
  were verified before removing its exact grants/lease and restoring source
  options. A new explicit one-off transaction used group-readable scoped Secret
  projections with **no added capabilities**, plus the independently proven empty
  filesystem-directory attestation. No retry/backoff writer was enabled.

## Remaining gates

The logical no-replay view does not preserve the ext4 journal as a block image or
prove recent-write survival, clean LiveSync reconciliation, pinned-runtime/index
behavior or authorization/revocation semantics after recovery. Offline extraction
verification is **not a runnable application restore drill**. Do not blindly
restore/reconnect old sync or authentication state, replay old Pod grants, rotate
shared credentials or release a write-enabled application owner from this record.

Weekly configurable coordinated clean backups with two-success retention,
controller qualification, human key escrow, full synthetic restore, meaningful
health/watchers/resources, remaining boundary tests and human-device checks stay
open. Any write-enabled same-worker recovery/restart is a separate explicit scope.
