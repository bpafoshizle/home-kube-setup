# Coordinated weekly clean backups

The workflow is implemented for an **opt-in, separate synthetic LiveSync 1.0.52
and read-only Cortex pilot**. It has not run against Kubernetes or Synology.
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
3. With the Deployment at zero, install transaction-only `ro,noload` Cortex PV
   mount options and release one gated capture Pod on the same worker. The worker
   must attest the actual serial and ext4 UUID, read-only device mount and
   empty `lost+found` if present. The Pod checks read-only source mounts, identity
   markers, capacity and scoped JSON/state via the production guard; it opens
   neither database. It captures complete vault, LiveSync and Cortex roots
   plus the deployment/storage configuration, pilot Cortex bearer and CHAP
   credentials. Pilot CouchDB credentials and E2EE material are in scoped
   LiveSync settings; no shared CouchDB administrator material is fetched.
4. The capture Pod authenticates and verifies the complete inventory before
   atomically placing the encrypted bundle in a private pending generation on
   the backup NFS volume. It authenticates the published pending path again
   and must exit 0. Pending generations cannot replace successes. Remove the
   exact helper Pod, recheck all workers and storage consumers, and restore the
   vetted normal mount options before preparing a replacement owner.
5. The runner writes a **fresh, exact-UID** grant for one gated replacement.
   The release policy requires the capture Pod's positive exit and verified
   staged receipt. After guards start both children, the runner verifies the
   same worker and actual block device, zero restarts, Cortex readiness and
   authenticated read-only MCP on localhost. It labels only the checked Pod
   for access and verifies its exact ready Service endpoint.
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
namespace, Helm release and vault identifier. Enable `weeklyBackupOptIn: true`
only with the 1.0.52 image, `accessHold: true`, read-only Cortex and no historical
proof projection. This chart flag only marks the Deployment as eligible; it
does not install a scheduler, bootstrap state, grant access or start maintenance.
Initial app readiness and its first exact-UID grant are separate prerequisites.

The target needs new synthetic roots, its own CouchDB account/database, its own
static Synology CHAP LUN and credentials, and a separate Retain NFS backup
destination. The backup root needs a `.weekly-backup-destination.json` file with
`{"vault":"<vault>","purpose":"weekly-clean-backup","pvUID":"<backup-pv-uid>"}` and a
real `weekly/` directory owned by UID 1000, mode 0700. Provide a separate
immutable, namespace-scoped Secret with a new raw 32-byte `key.bin`; keep an
independent key copy through the reviewed escrow process. No key values go in
the runner configuration, logs, command arguments or issue tracker. The
capture worker must not swap the private RAM configuration workspace.

On an always-on maintenance runner, use the reviewed checkout with Node,
Python 3.9+, kubectl with a named TLS-verified context, and pinned SSH host keys.
List **all Kubernetes nodes**, with addresses/SSH aliases providing the
reviewed read-only host checks (`sudo -n python3 -`, a root-equivalent SSH
principal). This runner is a trusted maintenance principal: its Kubernetes permissions include namespaced Lease,
Pod, Deployment, ConfigMap and read/exec/log access, and cluster Node/PV
inventory plus updating only the designated Cortex PV. Secret projection is
through the capture and publisher Pods; the runner does not fetch Secret data.
The Lease coordinates cooperating maintenance tools; it does not fence a
failed worker or protect against out-of-band changes by other administrators.
Keep manual maintenance and schedule changes under the same Lease; exclude
GitOps replica reconciliation or independent owner releases for this target.

Private runner JSON fields:

| Field | Required value |
|---|---|
| `context` | Explicit TLS-verified kubectl context |
| `namespace`, `deployment`, `vault` | Same fresh `obsidian-weekly-*` name |
| `deploymentUID`, `node` | Reviewed Deployment UID and selected ARM64 node |
| `workers` | Object mapping each Node name to a pinned SSH host or `user@host` |
| `keySecret` | Dedicated weekly key Secret name in the synthetic namespace |
| `keep` | Optional integer 2–100 (default 2) |
| `storage.vault`, `storage.sync`, `storage.destination` | Each contains `claim`, `claimUID`, `pvUID`, `source` (`server:/export`, from the bound PV, without a subPath) |
| `storage.cortex` | `claim`, `claimUID`, `pvUID`, exact PV `iscsi` spec object, `serial`, `filesystemUUID` |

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
