# Nightly `llm-wiki` curation

The systemd timer is set to **06:00 UTC** on `bletchley001`, the home-cluster control host that runs the live backup timer. Install it disabled; `CURATION_ENABLED=no` and `CURATION_GUARD_QUALIFIED=no` are additional independent gates.

## What it does

- Sweeps Markdown under `Sources/By Date/` and `Sources/Clippings/` and dated Markdown at the vault root (`YYYY-MM-DD` with an optional space, hyphen or underscore suffix). Exact UTF-8 content hashes drive revision detection; it never modifies the captures, including their frontmatter. Each run visits at most 40 candidates and attempts at most three revisions, rotating from a durable cursor. Unchanged notes do not use the model quota. Pending captures are included in the rotation, so one conflict does not halt catch-up.
- Ranks existing concept filenames against the source's vocabulary and selects up to five locally ranked excerpts. Ollama sees only the screened source prose and excerpt text, in addition to the task instructions. It gets no vault paths, note properties, attachments, unrelated full notes, or tools. Known credential/setup markers, embedded URL credentials, query parameters and opaque token patterns hold back the whole input; fenced/indented code and lines of inline code are omitted. Screening is conservative and heuristic: use the configured local endpoint when captures may contain secrets without recognizable markers. A screened revision is recorded without further retries until it changes and surfaces `SOURCE_SCREENED` on the first hold.
- Publishes exact source evidence with dated attribution, OKF 0.3 `sources` entries and matching footnotes. New supported concepts are `stable`; uncertain or conflicting new concepts are `draft`. Existing passages and verification events are preserved; new accounts are appended and disagreements are labeled. Meaningful updates set `generated`, so previously verified events remain as history according to the OKF 0.3 recency rule. No human verification is asserted. The runner merges missing links into relevant directory indexes and the bundle index, and writes date-grouped entries to `log.md`.
- Uses the private Cortex API only. The runner can create or append to concepts by conditional write, merge index links, and add log entries; it has no move/delete tool and no vault mount. Progress uses an authenticated encrypted journal, atomic rename, file and directory `fsync`, and per-step expected and intended content. Following a lost response, exact intended bytes count as an already landed write. Different bytes are a conflict, even if the write may have landed and then been edited. A disappeared source is held rather than creating further entries pointing to a missing capture.

## Production gate: conditional writes and runner identity

Current live Cortex exposes regular write and patch tools. Those do not provide a revision precondition against both Cortex and LiveSync writers. A client-side read followed by an ordinary edit, and an atomic rename preceded by a separate comparison, are not sufficient. The runner does not use these operations, including for creation.

The required private Cortex MCP tool contract is `vault_write_note_if_revision`:

| Argument | Meaning |
| --- | --- |
| `path` | Exact vault-relative `.md` path; enforce the same path and symlink restrictions as Cortex. |
| `expected_sha256` | SHA-256 of the exact UTF-8 note bytes returned by an unpaged `vault_read_note`, or JSON `null` for create-if-absent. |
| `content` | Exact replacement Markdown including frontmatter. |

Return one JSON text block: `{"status":"written","sha256":"…"}` for durably committed exact content, or `{"status":"conflict"}` when the precondition fails and nothing was changed. File absence must not be inferred from the search index. The compare and commit must be serialized with *every* writer at the write authority, including LiveSync. A Cortex-only lock is inadequate if LiveSync can write outside it. The pinned release does not meet this contract. A compatible version must also authenticate this runner with a dedicated, revocable private credential; the live release's shared static bearer is not a dedicated runner identity.

Before setting `CURATION_GUARD_QUALIFIED=yes`, qualify that specific Cortex/LiveSync combination using synthetic content. Verify stale updates and create collisions fail against an intervening LiveSync write, the winning bytes match exactly, and a response lost after commit can be reconciled through `vault_read_note`. Verify scoped authentication, read-after-write and the backup interlock on that host. The test fixture in this directory demonstrates the contract with SQLite conditional statements, not with production Cortex. The runner will refuse to run unless both the operator qualification flag and the advertised tool schema are present.

## Install disabled, then enable after qualification

1. `bletchley001` uses Python 3, PyYAML, `python3-cryptography`, `kubectl`, and the NFS client. Apply `journal-storage.yaml` and `backup-observer.yaml` to the home cluster. From the repository root run `ansible-playbook -i ansible/inventory/hosts -u ubuntu ansible/14-llm-wiki-curation.yml -e curation_mount_journal=true`. The playbook makes a dedicated non-login service account, installs the units disabled, and mounts only the separately provisioned Synology journal directory at `/srv/llm-wiki-curation`. It verifies the bound claim and records the NFS source in `runner.conf`; the runner refuses a different or missing mount. No vault directory is mounted. Do not install on a second scheduler host without first fencing the old one.
2. From `bletchley001`, run `install-backup-credential.py` as the deployment operator with local cluster-admin access and sudo. It builds an encrypted kubeconfig using the Kubernetes-issued token for only the scoped observer. Renew it by revoking and replacing the dedicated token in a maintenance window and regenerating the encrypted kubeconfig; the runner never gets the cluster-admin credential. The existing 04:00 UTC service is `obsidian-llm-wiki-backup.service`. Confirm it is `inactive` between backups.
3. Set `CORTEX_ENDPOINT` to the qualified private Cortex MCP URL. Install remaining credentials with `systemd-creds encrypt --name=<name> - <destination>`, feeding the input from the secret manager over stdin:

   | Name | Destination | Value |
   | --- | --- | --- |
   | `backup-kubeconfig` | `/etc/credstore.encrypted/llm-wiki-curation-backup-kubeconfig` | Scoped observer kubeconfig |
   | `cortex-token` | `/etc/credstore.encrypted/llm-wiki-curation-cortex` | Dedicated guarded Cortex bearer |
   | `ollama-token` | `/etc/credstore.encrypted/llm-wiki-curation-ollama` | Ollama Cloud API key |
   | `journal-key` | `/etc/credstore.encrypted/llm-wiki-curation-journal-key` | One persistent Fernet key, generated with `cryptography.fernet.Fernet.generate_key()` |

   Keep the journal key recoverable outside the scheduler host before the first write; losing it prevents resumption of partially published work. Do not generate a replacement key over a nonempty journal.

4. Keep `OLLAMA_ENDPOINT=https://ollama.com` and `OLLAMA_MODEL=glm-5.4` for Cloud. Verify that the account can call the configured model using **synthetic prose only** before enabling. To switch later, set `OLLAMA_LOCAL=yes` and the exact LAN/Tailscale Ollama URL and model. For unauthenticated local Ollama, clear `LoadCredentialEncrypted=` in a service drop-in and re-add the three non-Ollama credential lines. Bearer credentials require HTTPS. The runner does not follow redirects, use ambient HTTP proxies or fall back to another model or endpoint.
5. Run `systemctl daemon-reload` and confirm `systemctl is-enabled llm-wiki-curation.timer` returns `disabled`. After the production guard, runner credentials, journal mount and backup checks are qualified, set **both** gates to `yes`, remove `/etc/llm-wiki-curation/paused` if present, then run `sudo systemctl enable --now llm-wiki-curation.timer`. Confirm the next activation is 06:00 UTC with `systemctl list-timers llm-wiki-curation.timer`. No missed firings are replayed.

## Operate

- Pause future runs immediately with `sudo touch /etc/llm-wiki-curation/paused` or `sudo systemctl disable --now llm-wiki-curation.timer`. The pause file is checked before each publication; to stop the service as well, use `sudo systemctl stop llm-wiki-curation.service`. An in-flight request may already have committed; the next run reconciles it from the journal. Remove the pause file only when ready to resume.
- A nonblocking process lock prevents overlap on the pinned host. The runner checks the backup service and the existing maintenance Lease before work and before writes. Active/transitional service or a held Lease skips the run. An unknown/failed systemd state or an inaccessible Kubernetes API fails closed. The runner never acquires, clears or renews the backup Lease. A backup starting after a check can interrupt Cortex; the remaining steps are retried from the journal. No change is needed to the existing backup services.
- Successful work and skips are quiet. Errors make the systemd unit fail and emit fixed codes to `journalctl -u llm-wiki-curation.service`; logs omit paths, prompts, responses, server errors and credentials. When `EDIT_CONFLICT` persists, pause and inspect unfinished `pending-*` records locally with `Journal.get` and the managed journal key. Treat the decrypted record as vault data. Reconcile through Cortex with the current note and source, preserving the human version. Do not reset the expected hash, delete checkpoints, or force an overwrite to make a retry pass. A remaining operation whose exact intended content is already present completes on retry; any different content stays held for explicit operator resolution.

## Synthetic validation

```sh
cd kube/llm-wiki-curation
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v
```

The HTTP fixture tests repeated and revised inputs, loss of responses after concept/index/log commits, a human write inside the read-to-write window, changes following an unacknowledged commit, missing guard refusal, scope and screening, bounded catch-up, the local overlap lock and the backup service/Lease checks. It uses no live notes or provider calls.
