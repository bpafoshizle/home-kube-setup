# Coordinated vault backups

The workflow is opt-in for separate scoped LiveSync and Cortex owners.
Synthetic deployments are the default. An explicitly approved live owner must use
the dual-ext4 layout and set `weeklyBackupScope: live` in its chart and `scope`
to `live` in its runner configuration. A mismatched scope refuses preflight.
Cortex is read-only by default. A write-enabled live owner must set
`cortex.readOnly: false` in the chart and `cortexReadOnly: false` in the runner.
The runner checks both the serving process mode and vault mount, stops both apps
before capture, and still mounts all backup sources read-only.

The timer controls cadence independently of the namespace and storage names.
Live releases can use `obsidian-<vault>`. When moving an existing live release
from `obsidian-weekly-<vault>`, keep that original ID in chart `vaultId` and
runner `vault` so existing guards and encrypted generations retain their
identity. Set runner `namespace` and `deployment` to the new release name.
The original `obsidian-pilot` at 0/0 is ineligible. The old exit-1 stops, proof,
grant, crash capture and its key are outside this workflow.

## Transaction and evidence

1. Preflight requires one already healthy, access-approved, guarded owner on
   the selected ARM64 worker, with zero restarts, its current UID grant, and
   pinned, distinct Retain bindings. The runner acquires its namespace's
   exclusive maintenance Lease by create; even an expired Lease blocks retries.
2. Arm the exact Pod watch and verify its running container IDs before a
   UID/resourceVersion-tested scale-down. Require current exit 0 for **both**
   actual container IDs, after a deletion notice, within 14 seconds measured
   conservatively from before the scale request. `lastState`, a missing Pod,
   elapsed grace and vanishing sessions are insufficient. Wait for the Pod to
   disappear and inspect every worker for source mounts and target sessions.
3. With the Deployment at zero, install transaction-only `ro,noload` mount
   options for each application block PV and release one gated capture Pod on
   the same worker. The worker must attest the actual serial and ext4 UUID and
   read-only device mounts, including an empty Cortex `lost+found` if present.
   The Pod checks read-only source mounts, identity
   markers, capacity and scoped JSON/state via the production guard; it opens
   neither database. It captures complete vault, LiveSync and Cortex roots
   plus the deployment/storage configuration, pilot Cortex bearer and per-LUN CHAP
   credentials. Pilot CouchDB credentials and E2EE material are in scoped
   LiveSync settings; no shared CouchDB administrator material is fetched.
   For 1.0.58, also archive the database-local LiveSync sync parameters
   with a scoped, read-only CouchDB request. A clone of ordinary CouchDB
   revisions omits that document. Install the archived parameters on the
   isolated clone before any LiveSync client connects; do not copy replication
   checkpoints or log the document. A missing or changing document refuses
   capture. Older captures without it need the original matching parameters
   from a separately verified source before attempting a cloned-peer restore.
4. The capture Pod authenticates and verifies the complete inventory before
   atomically placing the encrypted bundle in a private pending generation on
   the backup NFS volume. It authenticates the published pending path again
   and must exit 0. Pending generations cannot replace successes. Remove the
   exact helper Pod, recheck all workers and storage consumers, and restore the
   vetted normal mount options before preparing a replacement owner.
5. The runner writes a **fresh, exact-UID** grant for one gated replacement.
   The release policy requires the capture Pod's positive exit and verified
   staged receipt. After guards start both children, the runner verifies the
   same worker and actual block devices, zero restarts, Cortex readiness and
    authenticated MCP and its configured read/write mode on localhost. It labels
    only the checked Pod
   for access and verifies its exact ready Service endpoint. With two block
   claims, both guards wait for the runner to attest the actual device numbers
   from the expected serials and filesystems after mounting. Linux `/dev/sd*`
   names may change between owners.
6. A destination-only Pod independently authenticates the pending ciphertext
   against the captured inventory and authenticates all prior generations
   before final publication. It fsyncs the renamed generation, verifies its
   published path, then retires only older verified generations beyond `keep`
   (default **2**). Crash captures, corrupt or foreign archives, incomplete
   captures and backwards time cannot displace existing successful archives.
   The runner records the exact retained list and actual publisher exit, removes
   transaction Pods/ConfigMaps, and deletes the exact Lease on success.

The runner emits JSON lines for stop, capture, resume, publication and completion.
Keep the runner output with the evidence for each qualification run. A staged
capture, a ready Deployment without exact resume evidence, and a run without
confirmed publication do not count as completed weekly backups. A single
completed run can retain only one generation; the two-success goal requires
two separate transactions. A third successful run demonstrates pruning.

## Configure a separate qualification target

Use a reviewed, freshly provisioned `obsidian-weekly-*` namespace with the same
namespace, Helm release and vault identifier. Start from [the weekly values
overlay](weekly-values.yaml), then add the exact identities for the new target.
It opts in but renders at zero replicas, with `accessHold: true` and read-only
Cortex, and cannot use a historical proof projection. It does not install a
scheduler, bootstrap state or grant access. Initial app readiness and its first
exact-UID grant are separate prerequisites.

The overlay pins LiveSync CLI **1.0.58** and Cortex **1.10.1**, the current
releases reviewed on December 27. Use CouchDB **3.5.4** for the separate
disposable instance (`couchdb@sha256:5f8a06dd9abc87a90bebd86aee882d402314d68ebc3149b916f82677d63ade8e`).
The older 1.0.52/NFS layout remains supported. An existing synthetic owner must
already run the guard version in this checkout; a different guard requires a
separately controlled chart and owner transition before using this runner.
[LiveSync 1.0.58](https://github.com/vrtmrz/obsidian-livesync/releases/tag/1.0.58)
moves active key/value and replication queue state to SQLite; the exact ARM64
artifact requires WAL. It must use a dedicated iSCSI/ext4 LiveSync state claim
and its initialized `state` subPath, separate from the Cortex LUN. The vault
still uses NFS. No migration of old NFS state is implied. The guard inspects
the active SQLite header without opening a database or importing old state.

Isolated local ARM64 checks used the pinned images: CouchDB 3.5.4 served an
exact synthetic fetch for LiveSync 1.0.58; its daemon exited 0 and the scoped
SQLite database reported `wal` and `integrity_check=ok` after the stop.
Cortex 1.10.1 passed bearer checks, an exact read, FTS, read-only tool checks,
exit 0 and post-stop integrity on SQLite 3.54.1. These are compatibility
checks, not NAS, backup or restore acceptance.

The target needs new synthetic roots, its own CouchDB account/database, its own
static Synology CHAP LUNs and credentials, and a separate Retain NFS backup
destination. The backup root needs a `.weekly-backup-destination.json` file with
`{"vault":"<vault>","purpose":"weekly-clean-backup","pvUID":"<backup-pv-uid>"}` and a
real `weekly/` directory owned by UID 1000, mode 0700. Provide a separate
immutable, namespace-scoped Secret with a new raw 32-byte `key.bin`; keep an
independent key copy through the reviewed escrow process. No key values go in
the runner configuration, logs, command arguments or issue tracker. The
capture worker must not swap the private RAM configuration workspace.

## Kubernetes schedule for `llm-wiki`

`kubectl apply -k kube/obsidian-pilot` installs the native 04:00 UTC `CronJob`
in `obsidian-llm-wiki`, suspended by default. Use `ConfigMap/llm-wiki-backup-site`
with the reviewed `runner.json` pins described below, `context: in-cluster`,
and `kubernetesProbeImage` set to the pinned ARM64 LiveSync image already used
by the capture worker. `workers` keys and values are exact node names. Keep the existing
`vault-backup` ServiceAccount and scoped bindings. The runtime is a Pod and
uses Kubernetes-projected identity; it needs no host kubeconfig or SSH key.
After adding or retiring a node, update the exact worker list in the site
ConfigMap and repeat the read-only preflight before the next scheduled backup.
An unexpected node is a backup refusal, not a node the runner ignores.

Worker checks run in short-lived, pinned privileged Pods with host PID access
to perform the same read-only device, mount, and session attestation. They
use no API token or persistent mounts. This is trusted cluster maintenance;
do not grant its ServiceAccount or Pod creation permission to vault clients.
The selected application storage owner, exact-exit checks, recovery capture,
seven-generation live retention and fail-closed maintenance Lease are
unchanged.

Qualify `weekly-backup.py --preflight` in a one-off Job from this template.
It performs the existing read-only live preflight and fresh worker checks;
it cannot start a capture or scale the vault down. Before enabling regular
Jobs, verify the legacy host service is idle, disable the old timer and verify
it cannot start another run. Then apply `kubectl apply -k kube/obsidian-backup-live`,
the overlay that keeps the qualified Kubernetes schedule active. Verify the first scheduled Job through encrypted
publication and exact owner resume. If it fails after acquiring the Lease,
use the existing maintenance recovery process; do not re-enable the old
timer or start another Job while that transaction is unresolved.

### Configuration for the legacy host runner

On an always-on maintenance runner, use the reviewed checkout with Node,
Python 3.9+, kubectl with a named TLS-verified context, and pinned SSH host keys.
List **all Kubernetes nodes**, with addresses/SSH aliases providing the
reviewed read-only host checks (`sudo -n python3 -`, a root-equivalent SSH
principal). This runner is a trusted maintenance principal: its Kubernetes permissions include namespaced Lease,
Pod, Deployment, ConfigMap and read/exec/log access, and cluster Node/PV
inventory plus updating only the designated application block PVs. Secret projection is
through the capture and publisher Pods; the runner does not fetch Secret data.
The Lease coordinates cooperating maintenance tools; it does not fence a
failed worker or protect against out-of-band changes by other administrators.
Keep manual maintenance and schedule changes under the same Lease; exclude
GitOps replica reconciliation or independent owner releases for this target.

Private runner JSON fields:

| Field | Required value |
|---|---|
| `context` | Explicit TLS-verified kubectl context |
| `namespace`, `deployment` | Same dedicated release name: `obsidian-weekly-*` (synthetic or existing live) or `obsidian-*` (live) |
| `vault` | Same name by default, or the exact previous `obsidian-weekly-<vault>` identity for a renamed live release |
| `deploymentUID`, `node` | Reviewed Deployment UID and selected ARM64 node |
| `workers` | Object mapping each Node name to a pinned SSH host or `user@host` |
| `keySecret` | Dedicated weekly key Secret name in the synthetic namespace |
| `cortexReadOnly` | Optional boolean (default `true`); `false` requires live scope and a matching chart |
| `curationGuard` | For the guarded `obsidian-llm-wiki` pair: `images` mapping `livesync` and `cortex` to the qualified digests, `credentialSecret` naming the dedicated Cortex-side bearer Secret, and exact `imagePullSecrets` list (`[]` for public images) |
| `keep` | Optional integer 2–100 (default 2) |
| `storage.vault`, `storage.destination` (`storage.sync` for 1.0.52) | Each contains `claim`, `claimUID`, `pvUID`, `source` (`server:/export`, from the bound PV, without a subPath) |
| `storage.cortex` (`storage.sync` for 1.0.58) | `claim`, `claimUID`, `pvUID`, exact PV `iscsi` spec object, `serial`, `filesystemUUID` |

Use the same entry point for a manual qualification run and the approved
schedule. A weekly cron example (Sunday 03:00 in the runner's time zone; adjust
the five schedule fields as needed):

```cron
0 3 * * 0 /usr/bin/python3 /srv/home-kube-setup/kube/obsidian-pilot/weekly-backup.py --config /etc/obsidian-weekly/pilot.json >> /var/log/obsidian-weekly/evidence.jsonl 2>&1
```

Set the cron `PATH` to the reviewed tool locations and use private log storage
and exit-status monitoring. Run the first qualification manually and review it
before enabling cron. This checkpoint did not provision or schedule anything.

## Refusal and qualification

On uncertain stop, ownership, storage, capture or resume, the transaction
halts at that phase with the Lease and any relevant objects retained. A new
candidate stays gated until checked; an already verified resumed Pod is not
automatically stopped on a later publication failure. If publication had already
committed when cleanup or reporting failed, inspect and authenticate the final
generation before classifying the result. No automatic retry,
repair, cross-worker reschedule, restore, credential rotation or stale grant
reuse. Inspect the exact transaction, Lease, replica target, Pod UIDs, PV
mount options and encrypted generation state before separately authorizing
any recovery. Never clear an ambiguous lock as part of the schedule.

Runtime acceptance requires fresh clean-stop and resume evidence on both
applications, exact mount/device evidence, two verified successes, retention
and failure-preservation evidence on the actual NAS. Independent key escrow,
full synthetic application restore and other pilot gates remain open.
[Pilot validation](https://github.com/bpafoshizle/home-kube-setup/issues/73)
precedes the [human cutover decision](https://github.com/bpafoshizle/home-kube-setup/issues/74).
