# Nightly `llm-wiki` curation

The Kubernetes `CronJob` is set to **06:00 UTC**. It ships suspended; `CURATION_ENABLED=no` and `CURATION_GUARD_QUALIFIED=no` are additional independent gates. The backup also has a [Kubernetes schedule](../obsidian-pilot/WEEKLY_BACKUP.md#kubernetes-schedule-for-llm-wiki) at **04:00 UTC**. Do not enable curation while any legacy backup timer remains enabled.

## What it does

- Sweeps Markdown under `Sources/By Date/` and `Sources/Clippings/` and dated Markdown at the vault root (`YYYY-MM-DD` with an optional space, hyphen or underscore suffix). Exact UTF-8 content hashes drive revision detection; it never modifies the captures, including their frontmatter. Each run visits at most 40 candidates and attempts at most three revisions, rotating from a durable cursor. Unchanged notes do not use the model quota. Pending captures are included in the rotation, so one conflict does not halt catch-up.
- Ranks existing concept filenames against the source's vocabulary and selects up to five locally ranked excerpts. Ollama sees only numbered segments of screened source prose and numbered concept excerpts, plus the task instructions. It returns an evidence ID; the runner looks up the original text to cite. It gets no vault paths, note properties, attachments, unrelated full notes, or tools. Known credential/setup markers, embedded URL credentials, query parameters and opaque token patterns hold back the whole input; fenced/indented code and lines of inline code are omitted. Screening is conservative and heuristic: use the configured local endpoint when captures may contain secrets without recognizable markers. A screened revision is recorded without further retries until it changes and surfaces `SOURCE_SCREENED` on the first hold.
- Publishes exact source evidence with dated attribution, OKF 0.3 `sources` entries and matching footnotes. New supported concepts are `stable`; uncertain or conflicting new concepts are `draft`. Existing passages and verification events are preserved; new accounts are appended and disagreements are labeled. Meaningful updates set `generated`, so previously verified events remain as history according to the OKF 0.3 recency rule. No human verification is asserted. The runner merges missing links into relevant directory indexes and the bundle index, and writes date-grouped entries to `log.md`.
- Uses the private Cortex API only. The runner can create or append to concepts by conditional write, merge index links, and add log entries; it has no move/delete tool and no vault mount. Progress uses an authenticated encrypted journal, atomic rename, file and directory `fsync`, and per-step expected and intended content. Following a lost response, exact intended bytes count as an already landed write. Different bytes are a conflict, even if the write may have landed and then been edited. A disappeared source is held rather than creating further entries pointing to a missing capture.

## Production gate: conditional writes and runner identity

The ordinary Cortex endpoint exposes regular write and patch tools. Those do not provide a revision precondition against both Cortex and LiveSync writers. The runner uses the separate `/mcp/curation` endpoint and its dedicated bearer, including for creation.

The required private Cortex MCP tool contract is `vault_write_note_if_revision`:

| Argument | Meaning |
| --- | --- |
| `path` | Exact vault-relative `.md` path; enforce the same path and symlink restrictions as Cortex. |
| `expected_sha256` | SHA-256 of the exact UTF-8 note bytes returned by an unpaged `vault_read_note`, or JSON `null` for create-if-absent. |
| `content` | Exact replacement Markdown including frontmatter. |

Return one JSON text block: `{"status":"written","sha256":"…"}` for durably committed exact content, or `{"status":"conflict"}` when the precondition fails and nothing was changed. File absence must not be inferred from the search index. The compare and commit must be serialized with *every* writer at the write authority, including LiveSync. The deployed pair combines a shared filesystem writer lock with an authoritative CouchDB revision check. The guarded endpoint accepts only the dedicated runner bearer and leaves the CouchDB and encryption settings inside LiveSync.

Before setting `CURATION_GUARD_QUALIFIED=yes`, qualify that specific Cortex/LiveSync combination using synthetic content. Verify stale updates and create collisions fail against an intervening LiveSync write, the winning bytes match exactly, and a response lost after commit can be reconciled through `vault_read_note`. Verify scoped authentication, read-after-write and the backup interlock in the cluster. The test fixture in this directory demonstrates the contract with SQLite conditional statements, not with production Cortex. The runner will refuse to run unless both the operator qualification flag and the advertised tool schema are present.

Run `node kube/llm-wiki-curation/verify-cortex.mjs <digest-pinned Cortex image>` to check stale revisions against the Cortex image in a network-isolated disposable container with only synthetic notes. Exit 2 means the guard is missing and an ordinary overwrite displaced the simulated human edit. Passing the standalone test is necessary but does not prove coordination with a real LiveSync writer.

The [guard fixture](write-guard/README.md) verifies the shared local lock and conditional CouchDB commit with two real LiveSync peers. It checks unpublished local edits, unmaterialized remote edits, a competing CouchDB commit and a lost response. The pinned live pair passed guarded authentication and an end-to-end backup from the standard CronJob template. See the [rollout evidence](https://github.com/bpafoshizle/home-kube-setup/issues/118#issuecomment-8297121878).

## Kubernetes deployment and enablement

1. Apply `kubectl apply -k kube/llm-wiki-curation`. The CronJob, its scoped ServiceAccount, and the separately retained Synology PVC are namespaced to `obsidian-llm-wiki`. Only this workload mounts the journal. Linux NFS locking must work across workers; ownership of the existing journal is UID `996`, GID `998`. The Pod fails closed if the journal is not a mounted NFS volume. The runtime uses a pinned ARM64 Python image and hash-pinned wheels. No vault directory is mounted.
2. Provide `Secret/llm-wiki-curation-credentials` through the cluster's credential workflow, with `journal-key` (the persistent Fernet key), `cortex-token` (a dedicated guarded Cortex bearer), and `ollama-token` (the Cloud API key). The journal key must remain recoverable. Do not replace the key over a nonempty journal. The Pod gets a short-lived Kubernetes API token automatically: it can inspect the named backup CronJob, Jobs in the vault namespace, and the maintenance Lease. No OS account, kubeconfig or SSH key is used.
3. Set `CORTEX_ENDPOINT` in `ConfigMap/llm-wiki-curation-settings` to the qualified private HTTPS MCP URL. Verify that a Pod using the runner's network settings can reach this URL with normal TLS hostname verification and discover the guarded tools with the dedicated bearer. Keep `OLLAMA_ENDPOINT=https://ollama.com` and `OLLAMA_MODEL=glm-5.4` for Cloud; verify model access with synthetic prose only. To switch, set `OLLAMA_LOCAL=yes` and the exact LAN/Tailscale endpoint and model. Omit `ollama-token` for unauthenticated local Ollama. Bearer credentials require HTTPS. No redirects, HTTP proxies, or provider fallback.
4. With the backup CronJob active and the live guard qualified, set both feature gates to `yes` in the settings ConfigMap and patch `CronJob/llm-wiki-curation` to `spec.suspend: false`. The CronJob runs at 06:00 UTC and accepts a scheduled start up to ten minutes late. Do not do this during that window if an immediate catch-up run is unwanted.

### Runner reachability

The curation schedule is suspended pending a private HTTPS path from the runner
Pod. A credential-free probe on the runner's node found:

| Path | Result |
| --- | --- |
| Runner node's Pod → Cortex Kubernetes Service | Service DNS resolved; Cortex returned the expected `401`. |
| Runner node's Pod → private Tailscale HTTPS hostname | DNS returned `ENOTFOUND`. |
| Runner node's Pod → Tailscale IP directly, retaining the TLS hostname | TCP connection timed out. |
| Tailnet-connected desktop → private Tailscale HTTPS hostname | DNS resolved; Cortex returned the expected `401`. |

The runner's node had no Tailscale client and routed the Tailnet IP through its
ordinary Ethernet interface. A DNS override alone will not give the Pod a
route. Qualify a scoped route to the private endpoint before enabling curation.
Use the in-cluster HTTP Service only as a credential-free diagnostic.

## Operate

- Pause future runs with `kubectl -n obsidian-llm-wiki patch cronjob llm-wiki-curation --type=merge -p '{"spec":{"suspend":true}}'`. To stop an in-flight run, terminate the exact curation Job as well. A request may already have committed; the next run reconciles it from the journal.
- `concurrencyPolicy: Forbid` blocks overlapping scheduled Jobs. An exclusive lock on the shared NFS journal also covers Jobs started manually. Pending or active backup Jobs and a held maintenance Lease skip curation before work and before publication. Missing backup configuration, a suspended backup schedule, and Kubernetes API errors fail closed. Curation never modifies the backup hold; a backup beginning after the last check can interrupt Cortex, and the journal preserves remaining steps.
- Successful work and skips are quiet. Failed Kubernetes Jobs and `kubectl logs job/<name> -c curation` expose fixed error codes, omitting note paths, prompts, responses, server errors and credentials. To diagnose a persistent `EDIT_CONFLICT`, pause and inspect unfinished `pending-*` records with `Journal.get` and the managed key. Preserve the human edit and complete any explicit reconciliation through Cortex; do not reset the expected hash or delete checkpoints to force a retry.

## Synthetic validation

```sh
cd kube/llm-wiki-curation
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v
```

The HTTP fixture tests repeated and revised inputs, loss of responses after concept/index/log commits, a human write inside the read-to-write window, changes following an unacknowledged commit, missing guard refusal, scope and screening, bounded catch-up, the local overlap lock and the backup service/Lease checks. It uses no live notes or provider calls.
