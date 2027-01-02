# Cortex / LiveSync write guard

The chart opts the live `llm-wiki` owner into a paired Cortex and LiveSync
runtime. `/mcp/curation` has a dedicated bearer and exposes listing, reading
and revision-checked writes. The ordinary Cortex endpoint keeps its own
bearer and toolset. The curation CronJob is suspended by default.

The overlays patch exact, hash-checked Cortex and LiveSync artifacts. The
two runtimes open the same lock file and use Linux `flock` on the inherited
open file description. LiveSync's filesystem mutation methods and Cortex's
vault write helpers participate. The live Cortex endpoint forwards the
guarded operation over a UID-restricted Unix socket on the shared in-memory
volume. LiveSync holds the lock and compares exact local and remote note
bytes to the requested revision.
It then uses LiveSync's `putDBEntryWithLiveBaseRevision` to commit at
CouchDB's document revision, leaving LiveSync to materialize the change.
The scoped CouchDB credential and vault encryption settings stay in
LiveSync. The guarded endpoint has no source mutation, delete or move capability.

From this directory, build and run the isolated fixture:

```sh
docker build --platform linux/arm64 -f Cortex.Dockerfile -t llm-wiki-cortex-guard:synthetic .
docker build --platform linux/arm64 -f LiveSync.Dockerfile -t llm-wiki-livesync-guard:synthetic .
node verify-replication.mjs --pending-remote --production-shape
```

The test uses two LiveSync CLI peers, an internal Docker network, a disposable
CouchDB with a scoped non-admin user, and a separate Cortex bearer. It checks that LiveSync waits on the
shared lock, a colliding create is refused, and a fresh conditional write
replicates. It also verifies that unpublished local edits and remotely
committed edits waiting for materialization block a write. Another process
commits inside the read-to-PUT window; CouchDB refuses the stale write.
After dropping a successful commit response, verification confirms the
same bytes and revision and no duplicate write. The test also starts the
production daemon entry point, writes through the private bridge and checks
materialization and clean shutdown. Omit `--production-shape` to exercise the
fixture-only direct mode, which requires the synthetic vault marker and CouchDB.

Add `--ollama` and provide the Ollama API key through stdin from a credential
store to feed the fixture with a GLM-5.4 proposal. Pass `--model <Ollama Cloud
model ID>` to test another model explicitly. Only hard-coded fictional
source text and an excerpt go to the configured Cloud provider; the key is
not passed to Docker. The default run uses fixed fixture text and never calls
Ollama.

Dispatch the **Build llm-wiki guarded images** workflow from reviewed `main`.
It qualifies a native ARM64 pair and publishes both digests. Set
`curationGuard.enabled` with those two digests in the live Helm values.
Use a dedicated Secret with `runner-token` for the Cortex side and place the
same bearer under `cortex-token` in the runner Secret. Configure the backup site
pins before the maintenance cutover. Keep the runner suspended until the new
owner and its full backup transaction have been verified.
