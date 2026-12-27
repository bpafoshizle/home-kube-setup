# Pilot storage incident — 2026-11-01

## Current disposition

**2026-11-08 update:** the separately approved first
[original-state recovery stage](ORIGINAL_RECOVERY_2026-11-08.md) passed on the same
worker (normal ext4 recovery mount and pinned original SQLite WAL/checkpoint/reopen
checks). The later [controlled application restart](APPLICATION_RESTART_2026-11-08.md)
passed: both applications now run with private read-only Cortex access. Root cause
remains unknown; no original clean-stop proof
was fabricated. The incident/read-only chronology below is historical.

**Historical incident hold:** offline, not accepted, no replacement owner released. The Deployment was
scaled from one replica to zero using a resourceVersion-tested patch. The Pod is
gone; Deployment readback is 0/0. `pilot-values.yaml` now carries an explicit
`maintenanceHold: true` so a later chart upgrade cannot inadvertently request a
restart. Removing the hold is not itself permission to release a new owner.

This was an observed failure, not an agent-initiated disruptive test. No existing
human vault/database/credentials or unrelated workload was changed.

## Evidence (read-only unless stated)

- Fresh check found `obsidian-pilot-6d8cbb8fc4-kvz8l`, UID
  `47322d58-1906-41d6-a7a1-1e23afa39909`, on the same bletchley002, 1/2 Ready.
  Cortex had 215 restarts at detailed inspection; LiveSync had 16 and was running.
  Cortex logs contained the fixed `PILOT_GUARD_START_REFUSED` signal. Raw upstream
  output and note/credential data were withheld.
- LiveSync's actual guard verification passed. Host read-only inspection found
  the exact Cortex ext4 mount at `/dev/sda`, required filenames with nonzero sizes,
  UID/GID 1000 root directory mode 0700 and about 4.91 GB available. This visible
  mount/metadata did **not** establish working storage.
- Bounded reads of `.pilot-storage.json`, `.pilot-cortex-state.json`, `index.db`
  and `oauth.db` all failed with Linux errno **5 (EIO)**. No application-state
  contents were printed or changed. The guard correctly refused startup.
- Kernel categories showed iSCSI transport errors through approximately
  `2026-11-01T06:01:08Z`, block I/O and ext4 errors around `06:05:20Z`, and an
  additional ext4 message at `06:10:31Z`. These are correlation timestamps, not a
  demonstrated root cause. Raw kernel lines were not published.
- Orderly scale-to-zero was the only workload mutation. The termination watcher
  observed container exits but **did not establish clean shutdown within its
  guard limit**. It exited nonzero and generated no successful clean-stop proof.
  Do not reinterpret Pod disappearance as clean shutdown or reuse the older proof.
- After Pod removal, all four eligible workers passed the existing read-only
  no-session check (changed=0). Readback on bletchley002 found no remaining old
  Pod/device mounts. Session disappearance alone is not fencing or recovery proof.
- NAS TCP ports 3260, 2049 and 5001 accepted connections from bletchley002 at the
  later check. Current reachability does not prove the target/LUN is healthy or
  establish why the previous connection failed.
- Browser-harness found no existing DSM tab. A new tab at the previously trusted
  `https://lynott.local:5001/` stopped at a certificate/privacy error. The warning
  was not bypassed, no password was requested, and DSM target/volume health has
  not been inspected. Human-established trusted management access is needed for
  that next read-only check; do not send NAS passwords in chat.

## Recovery boundary

No re-login, remount, filesystem repair, format, state bootstrap, credential
rotation, owner transfer or forced release was attempted. No real backup/key or
archive existed before this failure; a usable backup cannot be claimed now.

The normal maintenance controller must reject this incident's missing clean-stop
proof. It must not use backup authorization to bypass an exceptional recovery
hold. Before a deliberate recovery attempt, inspect NAS target/LUN/Volume health
and relevant transport history, establish no surviving writer/session/mount,
reverify exact LUN/serial/UUID and define a controlled offline filesystem check.
Any repair or application-state reconciliation must be considered separately;
never replace unreadable state with empty databases or reconnect stale sync/auth
state. Cross-node transfer still requires the physical-fencing contract.

Backup code and synthetic local tests may continue while offline. They are not
evidence that the damaged/unreadable pilot state has been backed up or restored.

## Read-only DSM follow-up — 2026-11-02

The human established a browser session. Browser-harness successfully used the
existing `https://lynott.local:5001/` DSM tab without bypassing a certificate
warning or requesting credentials. No NAS configuration, tests, services or
permissions were changed.

- Storage Manager reports Storage Pool 1 and Volume 1 Healthy; the displayed
  drives/cache are also Healthy. Volume 1 is Btrfs, approximately 40.33% used.
- SAN Manager reports `obsidian-pilot-cortex` LUN Healthy (5 GB allocated) and the
  expected target IQN Ready, CHAP enabled, Multiple Sessions disabled. These are
  NAS-side status observations, not client ext4 integrity or end-to-end I/O proof.
- The single SAN warning is the **expected 2026-10-29 missing-CHAP rejection**
  from the deliberate unauthenticated probe. No new incident-specific transport
  error was shown in that SAN log view.
- General system logs show failed email delivery (server response 401) on
  2026-11-01 at displayed local times 01:00:41, 01:16:41 and 01:36:42. Notification
  delivery therefore cannot be assumed to work. This is not evidence that email
  failure caused the iSCSI outage; notification repair is outside this pilot.
- The displayed General history shows the last boot entry on 2026-10-25, not at
  the incident time. No incident-time NAS restart/network event was visible in
  the inspected history. This is not an exhaustive event/transport audit, and
  local DSM timestamps have not been normalized to UTC.
- Cluster readback still reports Deployment 0/0. No reconnect, mount, filesystem
  check/repair, replacement release or application restart was attempted.

NAS health readback does not resolve the earlier EIO or establish clean shutdown.
The next proposed exceptional diagnostic is a separately confirmed, bounded
same-worker connection to the independently reverified LUN, **unmounted**
`e2fsck -f -n`, then session release. No journal replay, repair, filesystem mount
or application restart is included; findings must be reviewed first.

### Explicitly approved unmounted diagnostic — completed 2026-11-02

After the read-only DSM inspection, the human explicitly selected **“Run
read-only check”**: reconnect on bletchley002 only, verify exact identity, run
unmounted `e2fsck -f -n`, then disconnect. No repair/mount/journal replay or
application restart was included. This is exceptional diagnostic approval, not
a successful clean-stop proof or routine maintenance release.

Added a guarded local orchestrator `check-offline-cortex.py` and host diagnostic
`ansible/files/check-obsidian-pilot-cortex-offline.py`. Before and after the check,
all four workers verified stable IQNs, no iSCSI sessions and no pilot mounts;
cluster checks verified replicas zero, retained pre-mount gate, no active claim
consumer, exact bound PV/portal/LUN and healthy same selected worker. Diagnostics
used protected CHAP input over stdin, not secret-valued command arguments.

Initial preflight attempts refused rather than ignoring unreadable zombie-process
mount namespaces or overwriting pre-existing records. Inspection established that
the unreadable namespaces belonged to exited zombie processes; the scanner now
skips only EINVAL with proven zombie/dead status, never unreadable live namespaces.
Two existing manual root-owned 0600 **IPv6 discovery records without CHAP** were
also found. They were preserved byte-for-byte. The temporary IPv4 record format
differs from discovery records (optional TPGT); the first narrowly scoped creation
attempt refused before login and cleaned up its own record. Neither refused
attempt is filesystem-check evidence.

The completed run verified **5 GiB**, exact serial/LUN UUID
`9a583351-01a2-45f5-abed-b38a476594dd`, ext4 UUID
`256f8624-4e9c-45eb-95de-9103c3c955fe`, no partition children/holders and no mounts
across live process namespaces. Result:

- `e2fsck -f -n`: **exit 0**, all five passes observed.
- No uncorrected-error/operational-error flag, I/O-error mention or journal
  checksum-error mention in the bounded diagnostic report.
- **Journal replay intentionally skipped**. This is not a repaired/replayed
  filesystem, SQLite/authorization integrity check, application-state acceptance
  or proof that acknowledged data survived the interruption.
- Temporary session and IPv4 credential record removed; pre-existing other-portal
  records unchanged. All four workers again passed no-session/no-pilot-mount checks.
- Deployment remains **0/0**, no owner released, no filesystem mounted or service
  restarted. Transport failure root cause remains unproven.

Sanitized diagnostic digest:
`0f1cb5cd30991ab0bc0d72038ba8e78c23a6cc56f24d3bf47601ce79ad914f3a`.
Raw filesystem output was withheld; no note/credential content was printed.

Reproduction requires fresh explicit diagnostic approval, the protected local
pilot CHAP file, SSH privileges and the intended Kubernetes context:

```bash
python3 -B kube/obsidian-pilot/check-offline-cortex.py --authorized-read-only-check
```

This command is not a repair, owner-release, mount or application-restart path.
Next recovery scope must separately address controlled file/state readback and
SQLite consistency, including any pending WAL/journal recovery, before considering
a new owner. Do not use this exit-0 diagnostic as permission to lift the hold.

### Explicitly approved read-only state inspection — completed 2026-11-03

The human separately approved a read-only, no-journal-replay mount to inspect
saved state and SQLite consistency, without application restart. The same guarded
all-worker/cluster preflight was repeated; the exact LUN/serial/ext4 identity
matched, with no consumers, sessions, mounts or holders before connection.

The selected worker's temporary device was made block-read-only, then mounted
`ro,noload,nodev,nosuid,noexec` at a fresh private diagnostic mountpoint. Actual
mountinfo verified ext4, exact device major/minor, read-only flags and no-recovery
option. This was not a writable/recovery mount or a repair. Both the storage
identity and bootstrapped Cortex identity markers were readable and matched.

For SQLite, **six original files** (main/WAL/SHM for both `index.db` and `oauth.db`)
were copied to a private, bounded tmpfs directory; no active swap was present.
No worker-local durable database, application container/server or fallback state
was created. Only the copies were opened by SQLite; no source checkpoint or
authorization/session activation occurred. On host SQLite **3.45.1**:

- `index.db`: integrity check completed, **OK**; foreign-key check **OK**.
- `oauth.db`: integrity check completed, **OK**; foreign-key check **OK**.
- Source file metadata and SHA-256 hashes were rechecked after the copy checks;
  all original DB/companion bytes remained unchanged. Markers were verified again.
- The exact diagnostic mount was normally unmounted (no force/lazy unmount), RAM
  copies/directories removed, temporary session/IPv4 credential record removed,
  and pre-existing other-portal records preserved byte-for-byte.
- All four workers again passed no-session/no-pilot-mount checks. Deployment
  remains **0/0**, owner gate retained; no application restart or release occurred.

These results establish readable saved state and limited structural consistency of
the RAM copies. They do **not** prove all acknowledged writes survived, original
ext4 journal/WAL recovery is complete, revocation/session semantics are safe,
full-text freshness is correct, or the pinned Cortex SQLite **3.53.4** runtime has
accepted the recovered state. The transport root cause is still unknown.

Implementation: the offline orchestrator now accepts a **separate** explicit
`--authorized-state-inspection` mode and invokes
`ansible/files/inspect-obsidian-pilot-cortex-state.py` only through the same
guarded connection/cleanup lifecycle. Default fsck mode still never mounts.
Synthetic tests cover pending-WAL copying, source preservation, corrupt versus
unsupported SQLite features, unsafe paths/markers, read-only mount command policy
and cleanup after a simulated inspection failure. Reproduction needs fresh
explicit approval, not merely possession of the flag:

```bash
python3 -B kube/obsidian-pilot/check-offline-cortex.py --authorized-state-inspection
```

No real backup exists yet. Before a write-enabled recovery restart, preserve an
encrypted NAS-side **crash-consistent recovery capture** of the stopped state,
with an independently recoverable key and an explicit exceptional capture scope.
Do not count that as an orderly two-application weekly backup, silently bypass the
normal missing-clean-stop refusal, activate old authorization state or infer
restart permission from this read-only inspection.
